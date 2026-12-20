from wholesale import views as trade_views
from wholesale import order_views as trade_order_views
from wholesale import credit_views as trade_credit_views
from wholesale import invoice_review_views as trade_invoice_review_views
from wholesale import invoice_views as trade_invoice_views
from wholesale import refund_views as trade_refund_views
from wholesale import collection_views as trade_collection_views
from wholesale import statement_views as trade_statement_views
from wholesale import delivery_views as trade_delivery_views
from wholesale import return_review_views as trade_return_review_views
from wholesale import return_views as trade_return_views
from purchasing import refund_views
from purchasing import return_views
from django.urls import path
from .views import live, ready
from identity import views as identity
from workspace import views as workspace
from clinical import views as clinical
from catalog import views as catalog
from suppliers import views as suppliers
from purchasing import views as purchases
from purchasing import payment_source_views
from purchasing import payment_review_views
from purchasing import payment_views
from inventory import views as inventory
from inventory import reservation_views, operation_views, label_views, tracking_views
from inventory import cost_views, opening_views
from finance import views as finance
from finance import setup_views as accounting
from finance import journal_views as journals
from finance import report_views as reports
from sales import views as sales
from sales import shift_views as shifts
from sales import reconciliation_views as reconciliation
from sales import delivery_views as deliveries
from sales import return_views as returns
from sales import tax_views as taxes
from sales import order_views as orders
from sales import billing_views as billing
from sales import invoice_views as invoices
from sales import payment_views as payments
from sales import candidate_views as candidates
from sales import document_views as documents

urlpatterns = [
    path('trade-customers/',trade_views.index,name='trade-customers'),
    path('trade-customers/new/',trade_views.edit,name='trade-customer-new'),
    path('trade-customers/<uuid:customer_id>/edit/',trade_views.edit,name='trade-customer-edit'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/',trade_views.detail,name='trade-customer'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/prices/',trade_views.prices,name='trade-prices'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/',trade_order_views.index,name='trade-orders'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/new/',trade_order_views.edit,name='trade-order-new'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/<uuid:order_id>/',trade_order_views.detail,name='trade-order'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/<uuid:order_id>/edit/',trade_order_views.edit,name='trade-order-edit'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/<uuid:order_id>/cancel/',trade_order_views.cancel,name='trade-order-cancel'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/<uuid:order_id>/credit/',trade_credit_views.review,name='trade-order-credit'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/<uuid:order_id>/invoice-review/',trade_invoice_review_views.review,name='trade-invoice-review'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/orders/<uuid:order_id>/invoice-post/',trade_invoice_views.post,name='trade-invoice-post'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/invoices/<uuid:invoice_id>/',trade_invoice_views.detail,name='trade-invoice'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/invoices/<uuid:invoice_id>/reverse/',trade_invoice_views.reverse,name='trade-invoice-reverse'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/statement/',trade_statement_views.statement,name='trade-statement'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/invoices/<uuid:invoice_id>/deliver/<int:line_position>/',trade_delivery_views.create,name='trade-delivery-new'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/deliveries/<uuid:delivery_id>/',trade_delivery_views.detail,name='trade-delivery'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/deliveries/<uuid:delivery_id>/return-review/',trade_return_review_views.review,name='trade-return-review'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/deliveries/<uuid:delivery_id>/return/',trade_return_views.post,name='trade-return-post'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/returns/<uuid:return_id>/',trade_return_views.detail,name='trade-return'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/returns/<uuid:return_id>/reverse/',trade_return_views.reverse,name='trade-return-reverse'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/deliveries/<uuid:delivery_id>/reverse/',trade_delivery_views.reverse,name='trade-delivery-reverse'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/invoices/<uuid:invoice_id>/collect/<str:source_kind>/',trade_collection_views.collect,name='trade-collection-new'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/collections/<uuid:receipt_id>/',trade_collection_views.detail,name='trade-collection'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/collections/<uuid:receipt_id>/reverse/',trade_collection_views.reverse,name='trade-collection-reverse'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/invoices/<uuid:invoice_id>/refund/<str:source_kind>/',trade_refund_views.refund,name='trade-refund-new'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/refunds/<uuid:refund_id>/',trade_refund_views.detail,name='trade-refund'),
    path('trade-customers/<uuid:branch_id>/<uuid:customer_id>/refunds/<uuid:refund_id>/reverse/',trade_refund_views.reverse,name='trade-refund-reverse'),

    path('purchases/', purchases.index, name='purchases'),
    path('purchases/<uuid:branch_id>/', purchases.listing, name='purchase-list'),
    path('purchases/<uuid:branch_id>/new/', purchases.edit, name='purchase-new'),
    path('purchases/<uuid:branch_id>/<uuid:draft_id>/', purchases.detail, name='purchase-detail'),
    path('purchases/<uuid:branch_id>/<uuid:draft_id>/edit/', purchases.edit, name='purchase-edit'),
    path('purchases/<uuid:branch_id>/<uuid:draft_id>/cancel/', purchases.cancel, name='purchase-cancel'),
    path('purchases/<uuid:branch_id>/<uuid:draft_id>/preview/', purchases.preview, name='purchase-preview'),
    path('purchases/<uuid:branch_id>/<uuid:draft_id>/post/', purchases.post_purchase, name='purchase-post'),
    path('purchases/<uuid:branch_id>/invoices/<uuid:purchase_id>/', purchases.invoice_detail, name='purchase-invoice-detail'),
    path('purchases/<uuid:branch_id>/invoices/<uuid:purchase_id>/payment/', payment_review_views.prepare, name='supplier-payment-prepare'),
    path('purchases/<uuid:branch_id>/invoices/<uuid:purchase_id>/payment/confirm/', payment_views.confirm, name='supplier-payment-confirm'),
    path('purchase-returns/<uuid:branch_id>/line/<uuid:line_id>/', return_views.prepare, name='purchase-return-prepare'),
    path('purchase-returns/<uuid:branch_id>/line/<uuid:line_id>/confirm/', return_views.confirm, name='purchase-return-confirm'),
    path('purchase-returns/<uuid:branch_id>/<uuid:return_id>/', return_views.receipt, name='purchase-return-receipt'),
    path('purchase-returns/<uuid:branch_id>/<uuid:return_id>/correct/', return_views.correct, name='purchase-return-correct'),
    path('supplier-refunds/<uuid:branch_id>/invoice/<uuid:purchase_id>/', refund_views.prepare, name='supplier-refund-prepare'),
    path('supplier-refunds/<uuid:branch_id>/invoice/<uuid:purchase_id>/confirm/', refund_views.confirm, name='supplier-refund-confirm'),
    path('supplier-refunds/<uuid:branch_id>/<uuid:refund_id>/', refund_views.receipt, name='supplier-refund-receipt'),
    path('supplier-refunds/<uuid:branch_id>/<uuid:refund_id>/correct/', refund_views.correct, name='supplier-refund-correct'),
    path('supplier-payments/<uuid:branch_id>/<uuid:payment_id>/', payment_views.receipt, name='supplier-payment-receipt'),
    path('supplier-payments/<uuid:branch_id>/<uuid:payment_id>/correct/', payment_views.correct, name='supplier-payment-correct'),
    path('purchases/<uuid:branch_id>/invoices/<uuid:purchase_id>/reverse/', purchases.reverse_purchase, name='purchase-reverse'),
    path('inventory/cost-setup/<uuid:branch_id>/openings/', opening_views.history, name='cost-openings'),
    path('inventory/cost-setup/<uuid:branch_id>/openings/review/', opening_views.review, name='cost-opening-review'),
    path('inventory/cost-setup/<uuid:branch_id>/openings/approve/', opening_views.approve, name='cost-opening-approve'),
    path('inventory/cost-setup/<uuid:branch_id>/openings/<uuid:opening_id>/', opening_views.detail, name='cost-opening-detail'),
    path('inventory/cost-setup/<uuid:branch_id>/openings/<uuid:opening_id>/correct/', opening_views.correct, name='cost-opening-correct'),
    path('inventory/cost-setup/', cost_views.index, name='cost-setup'),
    path('inventory/cost-setup/<uuid:branch_id>/', cost_views.workspace, name='cost-setup-branch'),
    path('suppliers/', suppliers.index, name='suppliers'),
    path('supplier-payment-sources/', payment_source_views.index, name='supplier-payment-sources'),
    path('supplier-payment-sources/<uuid:branch_id>/<str:source_kind>/', payment_source_views.setup, name='supplier-payment-source'),
    path('suppliers/new/', suppliers.create, name='supplier-new'),
    path('suppliers/<uuid:supplier_id>/', suppliers.detail, name='supplier'),
    path('suppliers/<uuid:supplier_id>/edit/', suppliers.edit, name='supplier-edit'),
    path('suppliers/<uuid:supplier_id>/invoices/', suppliers.invoices, name='supplier-invoices'),
    path('sales/deliveries/<uuid:delivery_id>/returns/approve/', returns.approve, name='sales-return-approve'),
    path('sales/invoices/<uuid:invoice_id>/returns/', returns.history, name='sales-returns'),
    path('sales/returns/<uuid:return_id>/', returns.detail, name='sales-return'),
    path('sales/returns/<uuid:return_id>/correct/', returns.correct, name='sales-return-correct'),
    path('sales/deliveries/<uuid:delivery_id>/return-review/', returns.return_review, name='sales-return-review'),
    path('sales/invoices/<uuid:invoice_id>/deliveries/', deliveries.deliveries, name='sales-deliveries'),
    path('sales/deliveries/<uuid:delivery_id>/', deliveries.detail, name='sales-delivery'),
    path('sales/deliveries/<uuid:delivery_id>/correct/', deliveries.correct, name='sales-delivery-correct'),
    path("sales/billing/<uuid:order_id>/document/", documents.document_setup, name="sales-document"),
    path("sales/invoices/", invoices.invoice_list, name="sales-invoices"),
    path("sales/invoices/<uuid:invoice_id>/cash/", payments.cash_payments, name="sales-cash-payments"),
    path("sales/payments/<uuid:payment_id>/", payments.cash_receipt, name="sales-cash-receipt"),
    path("sales/payments/<uuid:payment_id>/refund/", payments.cash_receipt, {"refund": True}, name="sales-cash-refund-receipt"),
    path("sales/payments/<uuid:payment_id>/reverse/", payments.cash_reverse, name="sales-cash-reverse"),
    path("sales/invoices/<uuid:invoice_id>/candidates/", candidates.candidate_list, name="sales-candidates"),
    path("sales/invoices/<uuid:invoice_id>/work/<uuid:reservation_id>/candidates/<uuid:candidate_id>/", candidates.candidate_detail, name="sales-candidate"),
    path("sales/invoices/<uuid:invoice_id>/", invoices.invoice_detail, name="sales-invoice"),
    path("sales/posting-setup/", billing.posting_setup, name="sales-posting-setup"),
    path("sales/billing/", billing.billing_list, name="sales-billing-list"),
    path("sales/billing/<uuid:order_id>/", billing.billing_detail, name="sales-billing"),
    path("sales/orders/", orders.order_list, name="sales-orders"),
    path("sales/orders/new/<uuid:quote_id>/", orders.order_save, name="sales-order-new"),
    path("sales/orders/<uuid:order_id>/review/<uuid:quote_id>/", orders.order_save, name="sales-order-save"),
    path("sales/orders/<uuid:order_id>/requote/", orders.order_requote, name="sales-order-requote"),
    path("sales/orders/<uuid:order_id>/", orders.order_detail, name="sales-order"),
    path("sales/orders/<uuid:order_id>/revisions/<int:version>/", orders.order_revision, name="sales-order-revision"),
    path("sales/taxes/", taxes.treatments, name="sales-treatments"),
    path("sales/taxes/<uuid:variant_id>/", taxes.treatment_detail, name="sales-treatment"),
    path("sales/quotes/", taxes.quote_list, name="sales-quotes"),
    path("sales/quotes/new/", taxes.quote_new, name="sales-quote-new"),
    path("sales/quotes/<uuid:quote_id>/", taxes.quote_detail, name="sales-quote"),
    path("sales/shifts/", shifts.shift_list, name="sales-shifts"),
    path("sales/shifts/new/", shifts.shift_new, name="sales-shift-new"),
    path("sales/shifts/<uuid:shift_id>/reconciliation/", reconciliation.reconciliation, name="sales-shift-reconciliation"),
    path("sales/shifts/<uuid:shift_id>/", shifts.shift_detail, name="sales-shift"),
    path("sales/registers/", sales.registers, name="sales-registers"),
    path("sales/registers/new/", sales.register_new, name="sales-register-new"),
    path("sales/registers/<uuid:register_id>/", sales.register_detail, name="sales-register"),
    path("finance/reports/trial-balance/", reports.trial, name="finance-trial-balance"),
    path("finance/reports/ledger/", reports.ledger, name="finance-ledger"),
    path("finance/journals/", journals.journal_list, name="journal-drafts"),
    path("finance/journals/new/", journals.draft_edit, name="journal-new"),
    path("finance/journals/<uuid:draft_id>/", journals.draft_detail, name="journal-draft"),
    path("finance/journals/<uuid:draft_id>/edit/", journals.draft_edit, name="journal-edit"),
    path("finance/journals/<uuid:draft_id>/revisions/<int:version>/", journals.revision_detail, name="journal-revision"),
    path("finance/entries/", journals.entries, name="journal-entries"),
    path("finance/entries/<uuid:entry_id>/", journals.entry_detail, name="journal-entry"),
    path("finance/entries/<uuid:entry_id>/reverse/", journals.entry_reverse, name="journal-reverse"),
    path("finance/accounts/", accounting.accounts, name="finance-accounts"),
    path("finance/accounts/new/", accounting.account_new, name="finance-account-new"),
    path("finance/accounts/<uuid:account_id>/", accounting.account_detail, name="finance-account"),
    path("finance/periods/", accounting.periods, name="finance-periods"),
    path("finance/periods/new/", accounting.period_new, name="finance-period-new"),
    path("finance/periods/<uuid:period_id>/", accounting.period_detail, name="finance-period"),
    path("account/fiscal/", finance.fiscal_setup, name="fiscal-setup"),
    path("inventory/", tracking_views.home, name="inventory-home"),
    path("inventory/receiving/", tracking_views.receiving_catalog, name="stock-receiving-catalog"),
    path("inventory/receiving/<uuid:variant_id>/", tracking_views.receiving, name="stock-receive"),
    path("inventory/positions/", tracking_views.positions, name="stock-positions"),
    path("inventory/positions/<uuid:position_id>/<str:action>/", tracking_views.position_action, name="stock-position-action"),
    path("inventory/trace/", tracking_views.trace, name="stock-trace"),
    path("catalog/variants/<uuid:variant_id>/labels/", label_views.labels, name="variant-labels"),
    path("inventory/operations/", operation_views.operation_list, name="stock-operations"),
    path('inventory/count-requests/<uuid:request_id>/', operation_views.count_request_detail, name='stock-count-request'),
    path("inventory/operations/new/<int:balance_id>/<str:kind>/", operation_views.operation_new, name="stock-operation-new"),
    path("inventory/operations/<uuid:operation_id>/", operation_views.operation_detail, name="stock-operation"),
    path("inventory/reservations/", reservation_views.reservations, name="stock-reservations"),
    path("inventory/reservations/<uuid:reservation_id>/", reservation_views.reservation_detail, name="stock-reservation"),
    path("inventory/lenses/", inventory.lens_products, name="inventory-lenses"),
    path("inventory/lenses/<uuid:product_id>/", inventory.lens_matrix, name="lens-matrix"),
    path("inventory/receipts/confirm/", inventory.confirm_receipt, name="matrix-confirm"),
    path("inventory/receipts/<uuid:receipt_id>/", inventory.receipt_detail, name="stock-receipt"),
    path("catalog/", catalog.products, name="catalog-products"),
    path("catalog/new/", catalog.product_new, name="product-new"),
    path("catalog/products/<uuid:product_id>/", catalog.product_detail, name="product-detail"),
    path("catalog/products/<uuid:product_id>/edit/", catalog.product_edit, name="product-edit"),
    path("catalog/products/<uuid:product_id>/variants/new/", catalog.variant_new, name="variant-new"),
    path("catalog/variants/<uuid:variant_id>/", catalog.variant_detail, name="variant-detail"),
    path("catalog/variants/<uuid:variant_id>/edit/", catalog.variant_edit, name="variant-edit"),
    path("catalog/variants/<uuid:variant_id>/prices/new/", catalog.rule_new, name="price-rule-new"),
    path("catalog/prices/<uuid:rule_id>/disable/", catalog.rule_disable, name="price-rule-disable"),
    path("catalog/variants/<uuid:variant_id>/quote/", catalog.price_preview, name="price-preview"),
    path("customers/", clinical.customers, name="customers"),
    path("customers/new/", clinical.customer_new, name="customer-new"),
    path("customers/<uuid:customer_id>/", clinical.customer_detail, name="customer-detail"),
    path("customers/<uuid:customer_id>/edit/", clinical.customer_edit, name="customer-edit"),
    path("customers/<uuid:customer_id>/share/", clinical.customer_share, name="customer-share"),
    path("customers/<uuid:customer_id>/prescriptions/new/", clinical.prescription_new, name="prescription-new"),
    path("prescriptions/<uuid:prescription_id>/correct/", clinical.prescription_correct, name="prescription-correct"),
    path("prescriptions/<uuid:prescription_id>/v/<int:version>/", clinical.prescription_detail, name="prescription-detail"),
    path("prescriptions/<uuid:prescription_id>/v/<int:version>/image/", clinical.exam_image, name="exam-image"),
    path("health/live/", live), path("health/ready/", ready),
    path("auth/login/", identity.sign_in, name="login"),
    path("auth/logout/", identity.sign_out, name="logout"),
    path("auth/recovery/", identity.recovery, name="recovery"),
    path("auth/link/<str:purpose>/", identity.password_link, name="password-link"),
    path("", workspace.overview),
    path("account/", workspace.overview, name="account-home"),
    path("account/branches/", workspace.branches, name="account-branches"),
    path("account/branches/new/", workspace.branch_form, name="branch-new"),
    path("account/branches/<uuid:branch_id>/", workspace.branch_form, name="branch-edit"),
    path("account/branches/<uuid:branch_id>/state/", workspace.branch_state, name="branch-state"),
    path("account/branch/", identity.switch_branch, name="switch-branch"),
    path("account/audit/", workspace.events, name="account-audit"),
    path("account/members/", workspace.members, name="members"),
    path("account/members/invite/", workspace.invite, name="invite-member"),
    path("account/members/<uuid:member_id>/", workspace.member_detail, name="member-detail"),
    path("account/members/<uuid:member_id>/state/", workspace.member_state, name="member-state"),
    path("account/members/<uuid:member_id>/roles/", workspace.member_role, name="member-role"),
    path("account/members/<uuid:member_id>/roles/<int:assignment_id>/revoke/", workspace.revoke_assignment, name="revoke-assignment"),
    path("account/members/<uuid:member_id>/access/", workspace.member_branch_access, name="member-access"),
    path("account/members/<uuid:member_id>/send/<str:purpose>/", workspace.resend_link, name="resend-link"),
    path("account/roles/", workspace.roles, name="roles"),
    path("account/ownership/", workspace.ownership, name="ownership"),
]

handler403 = workspace.error_page
handler400 = lambda request, exception: workspace.error_page(request, exception, status=400)
handler404 = lambda request, exception: workspace.error_page(request, exception, status=404)
handler500 = lambda request: workspace.error_page(request, status=500)
