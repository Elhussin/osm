"""Small original synthetic C14N controls, not complete fiscal or signing fixtures."""
from .fiscal_xml import NS
from .canonical_hash import EXT


def canonical_controls():
    invoice = NS[""]
    head = f'<Invoice xmlns="{invoice}"'
    exclusions = f' xmlns:c="{NS["cbc"]}" xmlns:q="{NS["cac"]}" xmlns:x="{EXT}"'
    return [
        ("attributes_empty_element", (head+' z="2" a="1"><Item code="A" amount="2"/></Invoice>').encode(),
            (head+' a="1" z="2"><Item amount="2" code="A"></Item></Invoice>').encode()),
        ("unicode_cdata_lineends", (head+'><Item><![CDATA[ضوء & <x>]]></Item>\r\n</Invoice>').encode(),
            (head+'><Item>ضوء &amp; &lt;x&gt;</Item>\n</Invoice>').encode()),
        ("comments_and_processing_instructions", ('<?xml version="1.0" encoding="utf-8"?><!--before--><?probe before?>'+head+'><!--inside--></Invoice><?probe after?><!--after-->').encode(),
            ('<?probe before?>\n'+head+'></Invoice>\n<?probe after?>').encode()),
        ("exclusions_preserve_whitespace_and_namespace_bindings", (head+exclusions+'>\n<x:UBLExtensions><x:UBLExtension>omit</x:UBLExtension></x:UBLExtensions>\n<q:Signature>omit</q:Signature>\n<q:AdditionalDocumentReference><c:ID>QR</c:ID><c:Note>omit</c:Note></q:AdditionalDocumentReference>\n<c:ID>SYNTHETIC</c:ID>\n</Invoice>').encode(),
            (head+exclusions+'>\n\n\n\n<c:ID>SYNTHETIC</c:ID>\n</Invoice>').encode()),
        ("pih_and_nonexact_qr_id_retained", (head+exclusions+'><q:AdditionalDocumentReference><c:ID>PIH</c:ID></q:AdditionalDocumentReference><q:AdditionalDocumentReference><c:ID> QR </c:ID></q:AdditionalDocumentReference></Invoice>').encode(),
            (head+exclusions+'><q:AdditionalDocumentReference><c:ID>PIH</c:ID></q:AdditionalDocumentReference><q:AdditionalDocumentReference><c:ID> QR </c:ID></q:AdditionalDocumentReference></Invoice>').encode()),
        ("qr_string_value_with_cdata", (head+exclusions+'><q:AdditionalDocumentReference><c:ID>Q<![CDATA[R]]></c:ID></q:AdditionalDocumentReference></Invoice>').encode(),
            (head+exclusions+'></Invoice>').encode()),
        ("wrong_namespace_signature_retained", (head+' xmlns:q="urn:synthetic:other"><q:Signature>keep</q:Signature></Invoice>').encode(),
            (head+' xmlns:q="urn:synthetic:other"><q:Signature>keep</q:Signature></Invoice>').encode()),
        ("xml_attributes_retained", (head+' xml:id="synthetic" xml:base="https://example.invalid/a/"><Item xml:lang="ar"/></Invoice>').encode(),
            (head+' xml:base="https://example.invalid/a/" xml:id="synthetic"><Item xml:lang="ar"></Item></Invoice>').encode()),
    ]
