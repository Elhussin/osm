from decimal import Decimal
from django import forms
from django.forms import BaseFormSet,formset_factory
from workspace.forms import StyledForm


class DraftForm(StyledForm):
    supplier_code=forms.CharField(label='رمز المورد',max_length=30,widget=forms.TextInput(attrs={'list':'purchase-suppliers'}))
    reference=forms.CharField(label='مرجع فاتورة المورد',max_length=100)
    invoice_on=forms.DateField(label='تاريخ فاتورة المورد',widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    due_on=forms.DateField(label='تاريخ الاستحقاق',widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    reason=forms.CharField(label='سبب حفظ المسودة',max_length=300)
    expected_version=forms.IntegerField(min_value=0,max_value=2147483646,widget=forms.HiddenInput)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,fixed_supplier=False,**kwargs):
        super().__init__(*args,**kwargs)
        if fixed_supplier:self.fields['supplier_code'].disabled=True


class LineForm(StyledForm):
    sku=forms.CharField(label='رمز الصنف SKU',max_length=60,widget=forms.TextInput(attrs={'list':'purchase-items'}))
    unit=forms.ChoiceField(label='وحدة الصنف',choices=[('','اختر الوحدة'),('piece','قطعة / عدسة واحدة'),('pair','زوج عدسات'),('box','علبة')])
    quantity=forms.IntegerField(label='الكمية',min_value=1,max_value=1000000,initial=1)
    unit_cost=forms.DecimalField(label='تكلفة الوحدة دون الضريبة',max_digits=22,decimal_places=6,min_value=Decimal(0),
        help_text='تكلفة اقتناء صريحة حتى6 منازل؛ لا نعبئ سعر البيع تلقائيًا.')
    discount=forms.DecimalField(label='خصم مبلغ البند',max_digits=18,decimal_places=2,min_value=Decimal(0),initial='0.00')
    tax_amount=forms.DecimalField(label='ضريبة البند من فاتورة المورد',max_digits=18,decimal_places=2,min_value=Decimal(0),
        help_text='مبلغ صريح؛ أدخل 0.00 إن كان مبلغ الضريبة صفرًا. لا نستنتج نسبة ضريبية.')
    vat_basis=forms.ChoiceField(label='معالجة الضريبة المقترحة',choices=[('pending','غير محسومة'),('cost','مقترح إضافتها للتكلفة'),('recoverable','مقترح استردادها')],initial='pending')
    tax_evidence=forms.CharField(label='مرجع مراجعة الضريبة',max_length=300,required=False)
    zero_reason=forms.CharField(label='مبرر البند الصفري',max_length=300,required=False)
    lot_code=forms.CharField(label='رقم دفعة اللاصقة',max_length=80,required=False)
    expires_on=forms.DateField(label='صلاحية دفعة اللاصقة',required=False,widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    serial=forms.CharField(label='الرقم التسلسلي للجهاز',max_length=80,required=False)


class LineSet(BaseFormSet):
    def add_fields(self,form,index):
        super().add_fields(form,index)
        if 'DELETE' in form.fields:form.fields['DELETE'].label='إزالة هذا البند'
        if index is not None:
            for field in form.fields.values():
                field.label=f'{field.label} (البند {index+1})'
                field.widget.attrs['aria-label']=field.label
                field.widget.attrs.setdefault('class','control')


Lines=formset_factory(LineForm,formset=LineSet,extra=0,min_num=1,validate_min=True,
    max_num=40,validate_max=True,absolute_max=40,can_delete=True)


class CancelForm(StyledForm):
    expected_version=forms.IntegerField(min_value=1,max_value=2147483646,widget=forms.HiddenInput(attrs={'id':'cancel-version'}))
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    reason=forms.CharField(label='سبب إلغاء المسودة',max_length=300)
    confirmed=forms.BooleanField(label='أؤكد إلغاء المسودة دون حذف سجلها')


class PreviewForm(StyledForm):
    expected_version=forms.IntegerField(min_value=1,max_value=2147483647,widget=forms.HiddenInput(attrs={'id':'preview-version'}))
    stamp=forms.CharField(required=False,max_length=2000,widget=forms.HiddenInput)


class PostForm(StyledForm):
    expected_version=forms.IntegerField(min_value=1,max_value=2147483646,widget=forms.HiddenInput(attrs={'id':'post-version'}))
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    reason=forms.CharField(label='سبب ترحيل الشراء',max_length=300)
    confirmed=forms.BooleanField(label='أؤكد استلام البضاعة واعتماد فاتورة المورد وترحيل القيود والمخزون')


class ReverseForm(StyledForm):
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    reason=forms.CharField(label='سبب عكس الشراء',max_length=300)
    confirmed=forms.BooleanField(label='أؤكد عكس فاتورة الشراء واسترداد المخزون والقيود المحاسبية')
