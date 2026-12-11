# Runbook RB-BIL: Invoice and billing questions

Applies to: Subscription billing, invoices, tax lines
Owner: Billing Support (tier 2)
Last verified: 2026-11-21

## Symptoms
- The invoice total differs from the expected contract value.
- A seat change appears twice, or a credit is missing.
- Tax is charged twice, or charged in the wrong jurisdiction.

## First checks
1. **Billing > Invoices**: open the invoice, note the period, seats, and tax lines.
2. **Billing > Subscription**: check the seat change history for the period.
3. Confirm the billing country registered on the account.

## Known causes and fixes

### C1. Mid-cycle seat change (proration, prorated seats)
Adding seats on day 20 of a month produces a prorated charge plus a full charge next month.

Fix: explain the proration with the exact seat-days, and confirm the next invoice returns
to the contract value. Do not issue a credit when the proration is correct.

### C2. Duplicate subscription (charged twice)
A resubscribe after a failed payment can leave two active subscriptions.

Fix: cancel the duplicate subscription at the end of the current period, keep the original,
and credit any double charge in the same period.

### C3. Tax jurisdiction mismatch (VAT on the wrong country)
A billing address in one country with a VAT id in another applies the wrong rule.

Fix: correct the tax country on the billing profile and reissue the invoice. Tax changes
need Finance approval; open a Finance ticket with the invoice id.

### C4. Currency of the contract
Contracts in EUR but an invoice in USD produce an apparent mismatch from FX.

Fix: confirm the contract currency, explain the FX rate date, and note that the contract
currency is fixed for the term.

## Escalate when
- The customer asks for a refund, a credit note, or a tax reversal: only Finance can
  approve money leaving the account. Route to Finance with the invoice id and the reason.
- Korean customers billed by the EU entity: see the escalation policy, this case needs a
  human ruling.
