from django import forms
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_http_methods
from workspace.forms import StyledForm
from workspace.views import page,secured
from .delivery_views import QuantityField
from .return_review import review_return


class ReturnReviewForm(StyledForm):
    def __init__(self,*args,rows,**kwargs):
        super().__init__(*args,**kwargs)
        self.positions=[r['position'] for r in rows]
        for row in rows:
            label=f"كمية إرجاع {row['sku']} (البند {row['position']})"
            self.fields[f"quantity_{row['position']}"]=QuantityField(label=label,min_value=0,max_value=row['delivered'],required=False,
                help_text=f"المسلّم في هذه العملية: {row['delivered']} {row['unit']}.",
                widget=forms.NumberInput(attrs={'class':'control','aria-label':label,'step':1,'inputmode':'numeric'}))

    def clean(self):
        data=super().clean()
        if not self.errors and not any(data.get(f'quantity_{p}') for p in self.positions):
            raise ValidationError('اختر كمية موجبة لبند واحد على الأقل.')
        return data

    def selections(self):
        return [dict(position=p,quantity=self.cleaned_data[f'quantity_{p}']) for p in self.positions if self.cleaned_data.get(f'quantity_{p}')]


@require_http_methods(['GET','POST'])
@secured()
def return_review(request,delivery_id):
    try:data=review_return(request.user.pk,delivery_id=delivery_id)
    except ValidationError:
        return page(request,'sales/return_review.html',title='مراجعة المرتجع',active_page='billing',data=None,status=409)
    form=ReturnReviewForm(request.POST if request.method=='POST' else None,rows=data['rows'])
    if request.method=='POST' and form.is_valid():
        try:data=review_return(request.user.pk,delivery_id=delivery_id,selections=form.selections())
        except ValidationError as error:form.add_error(None,' '.join(error.messages))
    return page(request,'sales/return_review.html',title='مراجعة المرتجع',active_page='billing',data=data,form=form,
        status=422 if form.errors else 200)
