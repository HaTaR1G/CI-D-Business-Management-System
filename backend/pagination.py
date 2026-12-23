"""Validate paging inputs and bind filters for MySQL and SQLite lists."""
from urllib.parse import parse_qs


class Page:
    def __init__(self, query):
        values=parse_qs(query, max_num_fields=14)
        self.number=int(values.get("page",["1"])[-1])
        self.size=int(values.get("size",["20"])[-1])
        self.search=values.get("q",[""])[-1].strip().lower()
        self.filter=values.get("filter",[""])[-1]
        self.direction=values.get("sort",["desc"])[-1]
        self.sort_by=values.get("by",[""])[-1]
        self.customer=values.get("customer",[""])[-1].strip().lower()
        self.state=values.get("state",[""])[-1]
        self.start=values.get("from",[""])[-1]
        self.end=values.get("to",[""])[-1]
        from datetime import date
        if len(self.customer)>200 or any(x and date.fromisoformat(x).isoformat()!=x for x in (self.start,self.end)):
            raise ValueError("Invalid filters")
        if self.start and self.end and self.start>self.end:
            raise ValueError("Invalid date range")
        if self.number<1 or self.size not in (10,20,50,100) or len(self.search)>200 or self.direction not in ("asc","desc"):
            raise ValueError("Invalid pagination options")

    def order(self,choices,default):
        if self.sort_by and self.sort_by not in choices:
            raise ValueError("Invalid sort field")
        return choices[self.sort_by or default]

    def read(self, cur, mysql, select, source, params, order, search=(), filter_column=None, allowed=()):
        marker="%s" if mysql else "?"
        if self.filter and filter_column:
            if self.filter not in allowed:
                raise ValueError("Invalid filter")
            source+=f" AND {filter_column}={marker}"
            params=(*params,self.filter)
        if self.search and search:
            source+=" AND ("+" OR ".join(f"LOWER({column}) LIKE {marker} ESCAPE '!'" for column in search)+")"
            params=(*params,*([term(self.search)]*len(search)))
        cur.execute("SELECT COUNT(*) "+source,params)
        total=cur.fetchone()[0]
        number=min(self.number,max(1,(total+self.size-1)//self.size))
        meta={"total":total,"page":number,"size":self.size}
        if not total:
            return [],meta
        direction=self.direction.upper()
        sort=", ".join(column+" "+direction for column in order)
        cur.execute(f"{select} {source} ORDER BY {sort} LIMIT {marker} OFFSET {marker}",
                    (*params,self.size,(number-1)*self.size))
        return cur.fetchall(),meta


def result(rows, meta):
    return {**meta,"items":rows} if meta is not None else rows


def field(mysql, column, key):
    expression=f"JSON_EXTRACT({column},'$.{key}')"
    return f"JSON_UNQUOTE({expression})" if mysql else expression


def term(value):
    return "%"+value.replace("!","!!").replace("%","!%").replace("_","!_")+"%"
