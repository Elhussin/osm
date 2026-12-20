# ADR0103 — Purchase posting and reversal workspace, invoice details and operational UI

## Status
Accepted (2026-11-24)

## Context
ADR0102 completed the atomic backend posting and exact saved-cost reversal kernel for combined purchase invoices (`post_combined_purchase`, `reverse_combined_purchase`, `purchase_detail`).
The current milestone (`purchase_posting_workspace`) integrates these operations into the operational workspace:
1. Enabling authorized users to post an approved purchase draft (`post_purchase` view and `PostForm`).
2. Providing an immutable purchase invoice detail screen (`invoice_detail` view and `purchasing/invoice_detail.html`) displaying commercial header, line breakdown, tracking lots/serials, and double-entry financial journal.
3. Enabling authorized users to execute exact saved-cost reversals (`reverse_purchase` view and `ReverseForm`).
4. Reflecting the posted state on the purchase draft detail screen, linking directly to the posted invoice and disabling redundant edits or cancellations.

## Decisions

### 1. Posting Action & Form
* Form `PostForm`:
  * `expected_version`: hidden integer verifying the draft version at submission time.
  * `operation_key`: hidden UUID providing idempotency.
  * `reason`: CharField up to 300 characters recording the business reason for posting.
  * `confirmed`: BooleanField confirming physical receipt of goods and financial acceptance of the supplier invoice.
* Endpoint: `POST /purchases/<branch_id>/<draft_id>/post/` (`purchase-post`).
* Authority requirements: Caller must hold `stock.receive` and `ledger.post` on the branch.
* Redirection: On success, redirects (302) to `purchase-invoice-detail` with a success message.
* Idempotent replay: Resubmitting identical `operation_key` returns the existing `PurchaseInvoice` and redirects to it without error or duplicate effects.
* Failure: Invalid inputs, version conflicts, or validation errors return status 422 with localized Arabic error messages.

### 2. Purchase Invoice Detail View
* Endpoint: `GET /purchases/<branch_id>/invoices/<purchase_id>/` (`purchase-invoice-detail`).
* Authority requirements: Caller must hold `purchase.read` on the branch.
* Display elements:
  * Commercial header: supplier name and code, invoice date, due date, invoice reference, and normalized reference.
  * Reversal banner: If reversed, shows timestamp, reason, and link to reversing invoice. If is reversal, links to original invoice.
  * Financial totals: gross subtotal, VAT, total payable, inventory acquisition cost, and recoverable VAT.
  * Line items: line position, SKU, product name, unit, received quantity, unit cost, discount, subtotal, tax basis, tax amount, lot code & expiry (for contact lenses), serial number (for devices).
  * Double-entry journal breakdown: journal entry number, date, debit lines, credit lines, and balanced total.
  * Reversal form: If `can_reverse` is True and the caller holds `stock.reverse` and `ledger.reverse`, renders the `ReverseForm`.

### 3. Exact Saved-Cost Reversal Action & Form
* Form `ReverseForm`:
  * `operation_key`: hidden UUID.
  * `reason`: CharField up to 300 characters recording the reversal reason.
  * `confirmed`: BooleanField confirming physical return of stock and ledger reversal.
* Endpoint: `POST /purchases/<branch_id>/invoices/<purchase_id>/reverse/` (`purchase-reverse`).
* Authority requirements: Caller must hold `stock.reverse` and `ledger.reverse` on the branch.
* Redirection: On success, redirects (302) to `purchase-invoice-detail` for the newly created reversal invoice with a success message.
* Fail-closed validation: Fails closed (status 422) if physical stock is insufficient, if already reversed, or if attempting to reverse a reversal.

### 4. Integration with Draft Detail & Listing
* Draft detail (`purchase-detail`):
  * When `PurchaseInvoice.objects.filter(draft_id=draft_id, reverses__isnull=True).exists()`:
    * Displays "المسودة مرحّلة" with reference number and link to the posted invoice.
    * Disables editing and cancellation.
  * When unposted and draft state is `'draft'`:
    * If caller has `stock.receive` and `ledger.post`, displays `PostForm` allowing one-click execution.

## Consequences & Verification
* Full audit trail and idempotency are preserved across web requests.
* Strict CSRF and tenant isolation protect all mutating endpoints.
* Acceptance requires full test coverage in `purchasing_tests/test_workspace.py` covering positive posting, idempotent replay, version conflict, permission denials, invoice display, and exact reversal.
