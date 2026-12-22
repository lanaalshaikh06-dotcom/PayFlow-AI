# PayFlow Wallet – Bilingual Policy Knowledge Base (English)

# 1. [POL-OVERVIEW v1.0] Company Overview & Services

## 1.1 [POL-OVERVIEW-1] Services

PayFlow Wallet offers digital wallet management, wallet top-ups, internal money transfers between PayFlow users, online merchant payments, subscription payments and refund requests.

## 1.2 [POL-OVERVIEW-2] Out-of-scope services

Bank withdrawals, international remittances, foreign exchange and real banking integrations are not supported in the current prototype.

# 2. [POL-FEES v1.0] Fees & Limits Policy

## 2.1 [POL-FEES-1] Wallet balance and transaction limits

Maximum wallet balance: $2,000. Maximum single wallet transfer: $500. Maximum daily outgoing transfers: $1,000. Maximum single top-up: $500. Maximum daily top-ups: $1,500. Transactions exceeding these limits are rejected or flagged for review.

## 2.2 [POL-FEES-2] Transaction fees

Internal wallet transfer: $0.50. Wallet top-up, online merchant payment and refund processing are free. The fee is shown before the customer confirms a transfer. Failed or cancelled transfers are not charged a fee. The wallet balance must cover the amount plus the applicable fee.

## 2.3 [POL-FEES-3] Subscription prices

Subscription prices are set by the external merchant, not by PayFlow Wallet.

# 3. [POL-TXN v1.0] Transaction Processing Policy

## 3.1 [POL-TXN-1] Transaction statuses

Created, Pending, Processing, Completed, Failed, Cancelled and Reversed. Pending does not mean successful. Processing does not mean the recipient has received the money. Completed requires confirmation from the relevant records. Failed does not by itself prove the money was returned. Reversed must be supported by a recorded reversal event.

## 3.2 [POL-TXN-2] Expected processing times

Wallet transfer: usually within seconds (investigate after 30 minutes). Top-up: usually within 5 minutes (after 30 minutes). Merchant payment: usually within 2 minutes (after 15 minutes). Subscription payment: depends on merchant confirmation (after 30 minutes). Refund: 5–10 business days after approval (beyond 10 business days). These are service targets, not guaranteed times.

## 3.3 [POL-TXN-3] Source of truth

Transaction facts come from the transaction database. Provider confirmation records are compared with internal records; conflicting or incomplete records are flagged for investigation.

# 4. [POL-REFUND v1.0] Refund & Cancellation Policy

## 4.1 [POL-REFUND-1] Refund requests

Customers may request refunds for eligible transactions. Each request is evaluated using the original transaction, its status, merchant information, eligibility rules and supporting events. Submitting a request does not mean it is approved. Statuses: Requested, Under Review, Approved, Processing, Completed, Rejected.

## 4.2 [POL-REFUND-2] Cancellation rules

A wallet transfer can be cancelled only if it has not entered an irreversible processing stage. Completed transfers cannot be cancelled automatically by the AI agent. Completed merchant payments follow the merchant refund process. Any uncertain or disputed cancellation is escalated to a human support employee.

## 4.3 [POL-REFUND-3] Subscription cancellation

Cancelling a subscription does not automatically refund completed payments. Cancellation stops future renewals only when confirmed by the subscription system. A charge after a recorded cancellation must be investigated.

## 4.4 [POL-REFUND-4] AI limits

The AI agent cannot approve refunds or execute financial reversals independently.

# 5. [POL-COMPLAINT v1.0] Dispute & Complaint Handling Policy

## 5.1 [POL-COMPLAINT-1] Complaint categories

Delayed Transfer, Duplicate Charge, Unauthorized Transaction, Failed Payment, Missing Refund, Incorrect Recipient, Unexpected Subscription Charge, Account Access Problem, Unexpected Transaction Fee, and Other.

## 5.2 [POL-COMPLAINT-2] Priority levels

Priority 1 (Critical): unauthorized transactions, suspected account takeover, lost access with suspicious activity. Priority 2 (High): duplicate deductions, transfers not received after the expected period, missing refunds beyond the expected period, incorrect recipient. Priority 3 (Normal): general fee, subscription, processing-time or service questions.

## 5.3 [POL-COMPLAINT-3] Complaint statuses

New, Awaiting Information, Assigned, Under Investigation, Resolved and Closed.

## 5.4 [POL-COMPLAINT-4] Human escalation

A complaint is escalated when transaction information is inconsistent, unauthorized activity is suspected, a financial dispute needs investigation, no policy covers the situation, evidence is unavailable, the next step is unreliable, or an action requires human authorization. A structured summary is prepared before escalation.

# 6. [POL-KYC v1.0] Account & KYC Policy

## 6.1 [POL-KYC-1] Verified accounts

For the prototype, all test accounts are assumed to be identity-verified. Account access must be verified before sensitive transaction information is retrieved.

# 7. [POL-SECURITY v1.0] Security & Fraud Policy

## 7.1 [POL-SECURITY-1] Data protection rules

Customers can access only their own transaction information. A transaction ID alone is never proof of ownership. Passwords, PINs, OTP codes, CVV values and full card numbers must never be requested through chat. Personal and financial data is not exposed to unauthorized users.

## 7.2 [POL-SECURITY-2] Unauthorized activity

Reports of unauthorized transactions are Priority 1. The case is flagged immediately and directed to the security team. Unsupported accusations of fraud are avoided, and sensitive account details are not exposed.

## 7.3 [POL-SECURITY-3] AI action limits

The AI agent does not transfer money, approve refunds or perform irreversible financial actions without authorized controls.

# 8. [POL-SUPPORT v1.0] Customer Support & Escalation Policy

## 8.1 [POL-SUPPORT-1] Support agent permissions

Authorized support employees review complaints and transactions, investigate problems, update complaint status, approve or reject actions within their permissions, and escalate complex cases to specialized departments.

## 8.2 [POL-SUPPORT-2] Escalation summary

An escalation summary includes: complaint ID, customer ID, category, related transaction ID, reported issue, verified transaction facts, policy references, recommended next step and the escalation reason.
