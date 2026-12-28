"""Risposte HTTP e documenti sintetici: nessun dato reale nei campioni."""
import json

import requests


class Reply:
    """Risposta HTTP simulata: data e' il JSON (o il testo) restituito."""

    def __init__(self, data=None, status=200):
        self.data, self.status_code, self.ok = data, status, status < 400
        self.text = data if isinstance(data, str) else json.dumps(data)

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def make_pdf(*lines):
    """PDF minimo di una pagina, una riga di testo per argomento."""
    esc = lambda t: t.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    stream = ("BT /F1 10 Tf 40 800 Td 14 TL " + " ".join(f"({esc(l)}) Tj T*" for l in lines) + " ET").encode("cp1252")
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out)); out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref
