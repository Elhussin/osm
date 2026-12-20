"""Restricted test-profile composition/signing, never final fiscal issuance."""
import base64
from dataclasses import dataclass, field
from datetime import timezone
import hashlib
from xml.dom import Node
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from django.db import connection
from .canonical_hash import _parse, EXT, C14N11, InvoiceHash, canonical_invoice_hash, canonical_signed_info, canonical_signed_properties
from .fiscal_xml import NS, build_invoice_xml, checked_quote
from .protected_signing import sign_protected_digest
from .proof_bundle import ProofBundle, ProofBundleError, verify_proof_bundle
from .qr_source import QA_PROFILE
from .qr_tlv import decode_tlv
from .reference_verification import EXCLUSIONS, XPATH, SHA256
from .signed_info import DS, XADES, XMLNS, ECDSA_SHA256, SIGNED_PROPERTIES, context_fragment, signed_info_inputs
from .ubl_schema import SIG, SAC, SBC, XADES_METHOD


@dataclass(frozen=True)
class SignedCandidate:
    xml: bytes = field(repr=False)
    canonical: InvoiceHash
    bundle: ProofBundle
    can_finalize: bool = field(default=False,init=False)
    production_ready: bool = field(default=False,init=False)


def _qr(fields,kind):
    if any(not isinstance(v,bytes) or not 1 <= len(v) <= 255 for v in fields.values()):
        raise ProofBundleError('QR field exceeds supported byte bounds.')
    encoded=base64.b64encode(b''.join(bytes((tag,len(value)))+value for tag,value in fields.items())).decode('ascii')
    decode_tlv(encoded,kind=kind)
    return encoded


def compose_signed_candidate(unsigned, *, snapshot, fiscal_context, verification_context, expected_canonical_sha256, key_root, password_root):
    if connection.in_atomic_block:raise ProofBundleError('Composition/signing must run outside a database transaction.')
    context=verification_context
    if context.qr_profile!=QA_PROFILE or fiscal_context.qr is not None or type(unsigned) is not bytes or build_invoice_xml(snapshot,fiscal_context)!=unsigned:
        raise ProofBundleError('Independent exact unsigned source and explicit QA context required.')
    original=canonical_invoice_hash(unsigned,executable=context.executable)
    if original.canonical_sha256!=expected_canonical_sha256 or original.engine_sha256!=context.engine_sha256:
        raise ProofBundleError('Saved source or selected canonical engine differs.')
    certificate=x509.load_der_x509_certificate(context.certificate_der)
    quote=checked_quote(snapshot)
    # Independent generator; verify_qr_source re-derives/checks these values.
    fields={1:snapshot['seller']['legal_name'].encode('utf-8'),2:snapshot['seller']['vat_number'].encode('ascii'),
        3:fiscal_context.issued_at.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ').encode('ascii'),
        4:quote['totals']['tax_inclusive'].encode('ascii'),5:quote['totals']['vat'].encode('ascii'),
        6:bytes.fromhex(original.canonical_sha256),7:b'\0'*64,
        8:certificate.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)}
    if fiscal_context.kind=='simplified':fields[9]=certificate.signature
    _qr(fields,fiscal_context.kind)  # Bounds before private-key access.
    document=_parse(unsigned)
    try:
        for node in document.getElementsByTagName('*'):
            if (node.namespaceURI,node.localName) in ((EXT,'UBLExtensions'),(NS['cac'],'Signature'),(DS,'Signature')) or any(node.hasAttribute(a) for a in ('Id','ID','id','xml:id')):
                raise ProofBundleError('Unsigned source already contains signing scaffold/identifiers.')
        references=document.getElementsByTagNameNS(NS['cac'],'AdditionalDocumentReference')
        if any(any(c.nodeType==Node.ELEMENT_NODE and (c.namespaceURI,c.localName)==(NS['cbc'],'ID') and ''.join(t.data for t in c.childNodes if t.nodeType==Node.TEXT_NODE)=='QR' for c in ref.childNodes) for ref in references):
            raise ProofBundleError('Unsigned source already contains QR.')
        def add(parent,namespace,prefix,name,text=None,**attrs):
            node=document.createElementNS(namespace,prefix+':'+name)
            for key,value in attrs.items():node.setAttribute(key,value)
            if text is not None:node.appendChild(document.createTextNode(text))
            parent.appendChild(node)
            return node
        root=document.documentElement
        extensions=document.createElementNS(EXT,'ext:UBLExtensions');root.insertBefore(extensions,root.firstChild)
        extension=add(extensions,EXT,'ext','UBLExtension');add(extension,EXT,'ext','ExtensionURI',XADES_METHOD)
        apex=add(add(extension,EXT,'ext','ExtensionContent'),SIG,'sig','UBLDocumentSignatures')
        for prefix,namespace in (('sig',SIG),('sac',SAC),('sbc',SBC),('ds',DS),('xades',XADES)):
            apex.setAttributeNS(XMLNS,'xmlns:'+prefix,namespace)
        information=add(apex,SAC,'sac','SignatureInformation')
        add(information,NS['cbc'],'cbc','ID',context.signature_information_id)
        add(information,SBC,'sbc','ReferencedSignatureID',context.business_signature_id)
        signature=add(information,DS,'ds','Signature',Id='signature')
        info=add(signature,DS,'ds','SignedInfo')
        add(info,DS,'ds','CanonicalizationMethod',Algorithm=C14N11)
        add(info,DS,'ds','SignatureMethod',Algorithm=ECDSA_SHA256)
        reference=add(info,DS,'ds','Reference',URI='',Id='invoice-data')
        transforms=add(reference,DS,'ds','Transforms')
        for expression in EXCLUSIONS:add(add(transforms,DS,'ds','Transform',Algorithm=XPATH),DS,'ds','XPath',expression)
        add(transforms,DS,'ds','Transform',Algorithm=C14N11)
        add(reference,DS,'ds','DigestMethod',Algorithm=SHA256);add(reference,DS,'ds','DigestValue',original.invoice_hash)
        reference=add(info,DS,'ds','Reference',URI='#signed-properties',Type=SIGNED_PROPERTIES)
        add(add(reference,DS,'ds','Transforms'),DS,'ds','Transform',Algorithm=C14N11)
        add(reference,DS,'ds','DigestMethod',Algorithm=SHA256)
        properties_digest=add(reference,DS,'ds','DigestValue',base64.b64encode(b'\0'*32).decode())
        signature_value=add(signature,DS,'ds','SignatureValue',base64.b64encode(b'\0'*64).decode())
        add(add(add(signature,DS,'ds','KeyInfo'),DS,'ds','X509Data'),DS,'ds','X509Certificate',base64.b64encode(context.certificate_der).decode())
        properties=add(add(add(signature,DS,'ds','Object'),XADES,'xades','QualifyingProperties',Target='#signature'),XADES,'xades','SignedProperties',Id='signed-properties')
        signed=add(properties,XADES,'xades','SignedSignatureProperties')
        add(signed,XADES,'xades','SigningTime',fiscal_context.issued_at.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
        cert_digest=add(add(add(signed,XADES,'xades','SigningCertificateV2'),XADES,'xades','Cert'),XADES,'xades','CertDigest')
        add(cert_digest,DS,'ds','DigestMethod',Algorithm=SHA256);add(cert_digest,DS,'ds','DigestValue',base64.b64encode(hashlib.sha256(context.certificate_der).digest()).decode())
        policy=add(add(signed,XADES,'xades','SignaturePolicyIdentifier'),XADES,'xades','SignaturePolicyId')
        add(add(policy,XADES,'xades','SigPolicyId'),XADES,'xades','Identifier',context.expected_policy.identifier)
        policy_digest=add(policy,XADES,'xades','SigPolicyHash');add(policy_digest,DS,'ds','DigestMethod',Algorithm=SHA256)
        add(policy_digest,DS,'ds','DigestValue',base64.b64encode(context.expected_policy.sha256).decode())
        add(add(add(properties,XADES,'xades','SignedDataObjectProperties'),XADES,'xades','DataObjectFormat',ObjectReference='#invoice-data'),XADES,'xades','MimeType','text/xml')
        business=document.createElementNS(NS['cac'],'cac:Signature')
        suppliers=document.getElementsByTagNameNS(NS['cac'],'AccountingSupplierParty')
        if len(suppliers)!=1 or suppliers[0].parentNode is not root:raise ProofBundleError('Single root supplier required.')
        root.insertBefore(business,suppliers[0]);add(business,NS['cbc'],'cbc','ID',context.business_signature_id);add(business,NS['cbc'],'cbc','SignatureMethod',XADES_METHOD)
        canonical,_,engine=canonical_signed_properties(context_fragment(properties),executable=context.executable)
        if engine!=context.engine_sha256:raise ProofBundleError('Properties canonical engine differs.')
        properties_digest.firstChild.data=base64.b64encode(hashlib.sha256(canonical).digest()).decode()
        fragment,_=signed_info_inputs(document.toxml(encoding='utf-8'),certificate_der=context.certificate_der)
        canonical,_,engine=canonical_signed_info(fragment,executable=context.executable)
        if engine!=context.engine_sha256:raise ProofBundleError('SignedInfo canonical engine differs.')
        stamp=sign_protected_digest(hashlib.sha256(canonical).digest(),context=context,at=fiscal_context.issued_at,key_root=key_root,password_root=password_root)
        r,s=decode_dss_signature(base64.b64decode(stamp.signature_base64,validate=True))
        fields[7]=r.to_bytes(32,'big')+s.to_bytes(32,'big')
        signature_value.firstChild.data=base64.b64encode(fields[7]).decode()
        qr=document.createElementNS(NS['cac'],'cac:AdditionalDocumentReference');root.insertBefore(qr,business)
        add(qr,NS['cbc'],'cbc','ID','QR')
        add(add(qr,NS['cac'],'cac','Attachment'),NS['cbc'],'cbc','EmbeddedDocumentBinaryObject',_qr(fields,fiscal_context.kind),mimeCode='text/plain')
        xml=document.toxml(encoding='utf-8')
    finally:document.unlink()
    canonical=canonical_invoice_hash(xml,executable=context.executable)
    if canonical.canonical_sha256!=original.canonical_sha256 or canonical.engine_sha256!=context.engine_sha256:
        raise ProofBundleError('Signing changed financial source or engine.')
    bundle=verify_proof_bundle(xml,snapshot=snapshot,context=fiscal_context,certificate_der=context.certificate_der,expected_curve=context.expected_curve,
        expected_policy=context.expected_policy,qr_profile=context.qr_profile,schema_root=context.schema_root,schema_tree_sha256=context.schema_tree_sha256,
        schema_profile=context.schema_profile,signature_information_id=context.signature_information_id,business_signature_id=context.business_signature_id,executable=context.executable)
    return SignedCandidate(xml,canonical,bundle)
