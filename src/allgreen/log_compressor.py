"""Compress http/sql text logs before archiving: BLOB/base64 → ``<bytes>``, strip huge XML chunks."""
import json
import re
import urllib
from urllib import parse

from paprika import silent_catch
from src.mybootstrap_core_itskovichanton.logger import LogCompressor
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class LogCompressorImpl(LogCompressor):
    """compress(file) by logger type; compress_entry — one JSON record at runtime."""

    def compress(self, log_type: str, file: str) -> str:
        match log_type:
            case "http":
                return self._compress_http(file)
            case "sql":
                return self._compress_sql(file)
        return file

    def _preprocess_param_value(self, k: str, v):
        k = k.upper()
        if "BLOB" in k or "BASE64" in k:
            return "<bytes>"
        return v

    def _compress_bytearray(self, a: str):
        while True:
            start = a.find("bytearray")
            if start >= 0:
                before = a[0:start]
                end = a.find("')')")
                after = a[end:]
                a = before + "<bytes>" + after
            else:
                return a

    def _compress_sql(self, file):
        outfilename = f"{file}.compressed.txt"
        with open(outfilename, 'w', encoding='utf-8') as outfile:
            with open(file, 'r', encoding='utf-8') as infile:
                for a in infile:
                    a = a.encode('raw_unicode_escape').decode('unicode_escape')
                    a = self._compress_bytearray(a)
                    a = re.sub("query='[^']*'", "", a)
                    a = re.sub(r"parameters=\{[^{}]*\}", "", a)
                    a = a.replace("args=", "")
                    a = re.sub("with_descs=[^']*;", "", a)
                    a = re.sub("return_col_types=[^']*;", "", a)
                    a = a.replace(": , ,  ", ": ")
                    a = a.replace("Query:", "")
                    a = a.strip()

                    outfile.write(a)
        return outfilename

    def _compress_http(self, file):
        outfilename = f"{file}.compressed.txt"
        with open(outfilename, 'w', encoding='utf-8') as outfile:
            with open(file, 'r', encoding='utf-8') as infile:
                for a in infile:
                    try:
                        a = json.loads(a)
                    except:
                        continue

                    self._compress_entry_http(a)

                    outfile.write(json.dumps(a).encode('raw_unicode_escape').decode('unicode_escape'))
                    outfile.write("\n")

        return outfilename

    def compress_entry(self, log_type: str, e):
        match log_type:
            case "http":
                self._compress_entry_http(e)
            case "sql":
                self._compress_entry_sql(e)

    def _compress_entry_sql(self, e):
        ...

    @silent_catch
    def _compress_entry_http(self, e):
        rb = e.get("request-body")
        if rb:
            if type(rb) == dict:
                rb = {k: self._preprocess_param_value(k, v) for k, v in rb.items()}
            elif type(rb) == str and "Base64" in rb:
                rb = parse.parse_qs(parse.urlsplit(rb).path)
                rb = {k: self._preprocess_param_value(str(k), v[0]) for k, v in rb.items()}
                rb = urllib.parse.urlencode(rb)
            e["request-body"] = rb
        e.pop("response_headers", None)
        e.pop("msg", None)
        e['request_headers'].pop("host", None)
        # e['request_headers'].pop("sgn", None)
        e['request_headers'].pop("content-type", None)
        e['request_headers'].pop("accept-encoding", None)
        e['request_headers'].pop("accept", None)
        e['request_headers'].pop("cache-control", None)
        e['request_headers'].pop("x-forwarded-proto", None)
        e['request_headers'].pop("accept-language", None)
        e['request_headers'].pop("connection", None)
        e['request_headers'].pop("content-length", None)
        e['request_headers'].pop("caller-version-code", None)
        e['request_headers'].pop("caller-version-name", None)
        e["url"] = str(e["url"])

        # response = json.loads(e["response"])
        # r = response.get("result", None)
        # if type(r) == dict:
        #     rr = {k: self._preprocess_param_value(k, v) for k, v in r.items()}
        #     e["response"] = json.dumps(rr)