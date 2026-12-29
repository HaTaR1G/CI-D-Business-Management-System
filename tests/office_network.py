"""Offline LAN failover tests. All TLS traffic stays on loopback."""
from contextlib import closing
from http.client import HTTPSConnection
import json
from pathlib import Path
import socket
import ssl
import threading
import time
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, MagicMock

from backend import discovery as lan, network


class OfficeTests(TestCase):
    identity = "192.168.1.63"

    def test_wifi_and_adapter(self):
        cfg = dict(interface=4, network="Office", prefix=24, address=self.identity)
        with patch.object(lan.subprocess,"run") as run:
            for name, addresses, expected in [
                ("Office", [self.identity], self.identity),
                ("Office", ["192.168.1.88"], "192.168.1.88"),
                ("Office", ["192.168.1.88","192.168.1.89"], None),
                ("Other", [self.identity], None),
                ("Office", ["192.168.2.1"], None),
                ("Office", [], None)
            ]:
                run.return_value = SimpleNamespace(returncode=0,stdout=json.dumps(dict(name=name,addresses=addresses)).encode())
                self.assertEqual(lan.current_address(cfg),expected)
                self.assertIn("-InterfaceIndex 4", run.call_args.args[0][-1])

    def test_watch_checks_slowly_unless_addresses_change(self):
        with patch.object(lan.threading,"Thread") as thread, patch.object(lan.time,"sleep"):
            thread.return_value.is_alive.return_value = True
            watch = lan.AddressWatch()
            with patch.object(watch.changed,"wait",side_effect=[False,True,False,False,False,False]) as wait:
                for _ in range(4):
                    watch.wait()
                watch.settle()
                watch.wait()
                thread.return_value.is_alive.return_value = False
                watch.wait()
            # idle, change, settling check, idle again, after a lost address, listener unavailable
            self.assertEqual([call.args[0] for call in wait.call_args_list],[60,60,5,60,5,5])

    def test_windows_keeps_the_address_listener_waiting(self):
        watch = lan.AddressWatch()
        watch.listener.join(1)
        self.assertTrue(watch.listener.is_alive())

    def test_response_must_match(self):
        nonce = b"N"*16
        reply = lan.REPLY+nonce
        peer = ("192.168.1.77",lan.PORT)
        with patch.object(lan.secrets,"token_bytes",return_value=nonce), patch.object(socket,"socket") as factory:
            sock = factory.return_value.__enter__.return_value
            sock.getsockname.return_value = (self.identity,54321)
            sock.recvfrom.side_effect = [(reply,("192.168.2.77",lan.PORT)), (reply,(peer[0],9999)),
                                         (lan.REPLY+b"0"*16,peer), (reply,peer), (reply,peer), TimeoutError()]
            self.assertEqual(list(lan.candidates(self.identity,time.monotonic()+1)), [peer[0]])
            sock.sendto.assert_called_once_with(lan.QUERY+nonce,("192.168.1.255",lan.PORT))

    def test_no_profile_no_discovery(self):
        for host,port in [(self.identity,lan.PORT),("example.org",lan.PORT),(self.identity,443)]:
            self.assertIsNone(lan.for_profile({},(host,port,None)))
            if host != self.identity or port != lan.PORT:
                self.assertIsNone(lan.for_profile({"certificate":"unused"},(host,port,None)))

    def test_offline_cooldown(self):
        ep = lan.Endpoint(self.identity,None,None)
        with patch.object(ep,"dial",side_effect=TimeoutError()), patch.object(lan,"candidates",return_value=[]) as find:
            for _ in range(3):
                with self.assertRaises(OSError):
                    ep.connect()
            find.assert_called_once()

    def test_no_replay_after_send_and_auto_retry_only_on_page(self):
        ep = MagicMock()
        req = SimpleNamespace(server=SimpleNamespace(upstream=(self.identity,lan.PORT,None),office=ep),
                              path="/api/drafts", command="POST", headers={}, local_request=lambda:True,
                              reply=MagicMock())
        with patch.object(network.http_input,"body",return_value=b"{}"), patch.object(network,"HTTPSConnection") as conn:
            conn.return_value.getresponse.side_effect = ConnectionResetError()
            network.relay(req)
            conn.return_value.request.assert_called_once()
            ep.connect.assert_called_once()
            self.assertEqual(req.reply.call_args.args[0],503)
            self.assertIsInstance(req.reply.call_args.args[1],dict)
            req.path,req.command = "/","GET"
            ep.connect.side_effect = TimeoutError()
            network.relay(req)
            self.assertIn(b"http-equiv=refresh",req.reply.call_args.args[1])

    def test_new_ip_uses_original_identity_and_rejects_other_certificate(self):
        with TemporaryDirectory() as tmp, patch.object(network,"HOME",Path(tmp)/"good"):
            def setup():
                path = Path(tmp)/"profile.json"
                network.provision(self.identity,24,4,"Office",path)
                profile = json.loads(path.read_text("utf8"))
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                pem = network.win32crypt.CryptUnprotectData((network.HOME/"tls.key").read_bytes(),None,None,None,0)[1]
                key = Path(tmp)/"test.pem"
                key.write_bytes(pem)
                context.load_cert_chain(network.HOME/"server.pem",key)
                return profile,context
            profile,good = setup()
            with patch.object(network,"HOME",Path(tmp)/"wrong"):
                _,wrong = setup()
            upstream = network.upstream(profile)
            ep = lan.for_profile(profile,upstream)
            data = []
            with socket.socket() as srv:
                srv.bind(("127.0.0.1",0))
                srv.listen()
                srv.settimeout(5)
                def serve():
                    for ctx in (wrong,good,good):
                        with srv.accept()[0] as raw:
                            raw.settimeout(3)
                            try:
                                with ctx.wrap_socket(raw,server_side=True) as tls:
                                    data.append(tls.recv(4096))
                                    tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
                            except ssl.SSLError:
                                data.append(b"rejected")
                worker = threading.Thread(target=serve,daemon=True)
                worker.start()
                original = socket.create_connection
                def route(destination,timeout):
                    if destination[0] == self.identity:
                        raise TimeoutError()
                    return original(srv.getsockname(),timeout=timeout)
                with patch.object(socket,"create_connection",side_effect=route), patch.object(
                        lan,"candidates",return_value=["192.168.1.81","192.168.1.82"]) as find:
                    for _ in range(2):
                        with closing(HTTPSConnection(self.identity,lan.PORT,context=upstream[2])) as conn:
                            conn.sock = ep.connect()
                            conn.request("GET","/")
                            self.assertEqual(conn.getresponse().status,200)
                    find.assert_called_once()
                worker.join(6)
            self.assertEqual(ep.last,"192.168.1.82")
            self.assertEqual(data[0],b"rejected")
            self.assertEqual(len(data),3)
            self.assertIn(b"Host: 192.168.1.63:18443",data[1])
