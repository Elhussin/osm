import base64
from dataclasses import asdict
import hashlib
from django.test import SimpleTestCase
from sales.qr_tlv import decode_tlv, bind_qr_transport, QrBindingError
from sales.fiscal_xml import build_invoice_xml
from .fiscal_fixtures import financial_snapshot, fiscal_context


def encode(values):
    return base64.b64encode(b"".join(bytes((tag,len(value)))+value for tag,value in values.items())).decode()


class QrTlvTests(SimpleTestCase):
    def values(self, kind="simplified"):
        # Binary fields are opaque controls, not a signed invoice or certificate.
        fields = {1:"متجر بصريات".encode(),2:b"300000000000003",3:b"2026-11-13T12:00:00Z",4:b"115.00",5:b"15.00",6:bytes(range(32)),7:b"synthetic-signature",8:b"synthetic-key"}
        if kind == "simplified": fields[9] = b"synthetic-ca-signature"
        return fields

    def xml(self, fields):
        return build_invoice_xml(financial_snapshot(),fiscal_context(qr=encode(fields)))

    def test_arabic_byte_lengths_binary_fields_and_both_document_kinds(self):
        for kind in ("standard","simplified"):
            fields=self.values(kind); encoded=encode(fields); xml=self.xml(fields)
            self.assertEqual(decode_tlv(encoded,kind=kind),tuple(fields.values()))
            proof=bind_qr_transport(xml,kind=kind,expected_fields=fields)
            self.assertEqual(proof.source_sha256,hashlib.sha256(xml).hexdigest())
            self.assertEqual(proof.field_count,len(fields))
            self.assertTrue(proof.expected_bytes_matched)
            self.assertFalse(any(v for k,v in asdict(proof).items() if k.endswith("verified") or k in ("can_finalize","production_ready","provider_profile_approved")))

    def test_each_field_substitution_is_rejected_without_raw_values(self):
        fields=self.values(); xml=self.xml(fields)
        for tag in fields:
            expected=dict(fields);expected[tag]=b"SECRET-EXPECTED"
            with self.assertRaises(QrBindingError) as caught:bind_qr_transport(xml,kind="simplified",expected_fields=expected)
            self.assertNotIn("SECRET",str(caught.exception))

    def test_malformed_tlv_base64_order_cardinality_and_text(self):
        fields=self.values();raw=base64.b64decode(encode(fields))
        invalid=["", "!", "é", encode(fields)+"\n", "A"*701, "Zh=="]
        invalid += [base64.b64encode(v).decode() for v in (raw[:-1],raw+b"\x09\x01x",b"\x01\x00"+raw[2:],b"\x01\xffx",raw[2:],b"\x02"+raw[1:])]
        for value in (b"\xff",b"\x00",b"\xc2\x85"):
            changed=dict(fields);changed[1]=value;invalid.append(encode(changed))
        for encoded in invalid:
            with self.assertRaises(QrBindingError):decode_tlv(encoded,kind="simplified")
        with self.assertRaises(QrBindingError):decode_tlv(encode(self.values("standard")),kind="simplified")
        with self.assertRaises(QrBindingError):decode_tlv(encode(fields),kind="standard")

    def test_bounds_use_utf8_octets_and_total_base64_length(self):
        fields=self.values();fields[1]="ع".encode()*127+b"x"
        self.assertEqual(len(decode_tlv(encode(fields),kind="simplified")[0]),255)
        fields[7]=b"x"*255
        self.assertGreater(len(encode(fields)),700)
        with self.assertRaises(QrBindingError):decode_tlv(encode(fields),kind="simplified")

    def test_xml_reference_wrapping_duplicates_mime_and_nested_content_rejected(self):
        fields=self.values();xml=self.xml(fields)
        from xml.dom import minidom
        from sales.fiscal_xml import NS
        for mode in ("duplicate","nested","mime","markup","missing"):
            doc=minidom.parseString(xml)
            try:
                refs=doc.getElementsByTagNameNS(NS['cac'],'AdditionalDocumentReference')
                ref=next(r for r in refs if r.getElementsByTagNameNS(NS['cbc'],'ID')[0].firstChild.data=='QR')
                payload=ref.getElementsByTagNameNS(NS['cbc'],'EmbeddedDocumentBinaryObject')[0]
                if mode=='duplicate':doc.documentElement.appendChild(ref.cloneNode(True))
                elif mode=='nested':doc.documentElement.firstChild.appendChild(ref)
                elif mode=='mime':payload.setAttribute('mimeCode','application/octet-stream')
                elif mode=='markup':payload.appendChild(doc.createElement('extra'))
                else:ref.parentNode.removeChild(ref)
                with self.assertRaises(ValueError):bind_qr_transport(doc.toxml(encoding='utf-8'),kind='simplified',expected_fields=fields)
            finally:doc.unlink()

    def test_context_type_missing_fields_and_unknown_kind_rejected(self):
        fields=self.values();xml=self.xml(fields)
        for expected in (None,{},list(fields.values()),dict(fields,extra=b'x'),{**fields,1:'text'},{**fields,1:b''},{**fields,1:b'x'*256},{**fields,True:b'x'}):
            # bool keys alias 1 in Python; construct one explicitly to test type guard.
            if isinstance(expected,dict) and True in expected and expected.get(1)==b'x':expected={True:b'x',**{k:v for k,v in fields.items() if k!=1}}
            with self.assertRaises(QrBindingError):bind_qr_transport(xml,kind='simplified',expected_fields=expected)
        with self.assertRaises(QrBindingError):bind_qr_transport(xml,kind='unknown',expected_fields=fields)
        with self.assertRaises(ValueError):bind_qr_transport(b'<!DOCTYPE Invoice><Invoice/>',kind='simplified',expected_fields=fields)
