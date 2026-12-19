"""Shared browser actions for the explicit two-person physical count workflow."""
from asgiref.sync import sync_to_async
from django_tenants.utils import tenant_context
from playwright.async_api import expect
from inventory.models import StockOperation


async def approve_count(page, request_url):
    await page.goto(request_url)
    await page.get_by_label('راجعت العدّ والقيمة والإصدارات وأعتمد هذا الطلب', exact=True).check()
    await page.get_by_role('button', name='اعتماد الطلب وترحيله', exact=True).click()
    await page.wait_for_url('**/inventory/operations/*/')


async def record_count(counter, approver, url, quantity, reason):
    await counter.goto(url)
    await counter.get_by_label('الكمية الفعلية المعدودة', exact=True).fill(str(quantity))
    await counter.get_by_label('سبب العملية', exact=True).fill(reason)
    await counter.get_by_role('button', name='حفظ طلب الجرد', exact=True).click()
    await counter.wait_for_url('**/inventory/count-requests/*/')
    await expect(counter.get_by_role('button', name='اعتماد الطلب وترحيله', exact=True)).to_have_count(0)
    await approve_count(approver, counter.url)


async def correct_count(counter, approver, operation_url, reason):
    await counter.goto(operation_url)
    await counter.get_by_text('عكس العملية', exact=True).click()
    await counter.get_by_label('سبب العكس', exact=True).fill(reason)
    await counter.get_by_role('button', name='اعتماد العكس', exact=True).click()
    await counter.wait_for_url('**/inventory/count-requests/*/')
    await expect(counter.get_by_role('button', name='اعتماد الطلب وترحيله', exact=True)).to_have_count(0)
    await approve_count(approver, counter.url)


async def verify_count_actors(test, company):
    def verify():
        with tenant_context(company):
            rows = list(StockOperation.objects.filter(count_request__isnull=False).select_related('count_request'))
            test.assertTrue(rows)
            for row in rows:
                test.assertNotEqual(row.created_by_id, row.count_request.created_by_id)
    await sync_to_async(verify, thread_sensitive=True)()
