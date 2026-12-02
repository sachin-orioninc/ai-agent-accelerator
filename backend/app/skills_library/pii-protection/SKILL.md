---
name: pii-protection
description: Rules for handling personal and sensitive data (PII, payment data, credentials). Use whenever a request or tool result contains personal details, account data or anything that looks like a secret.
---

# PII & sensitive data protection

## Never
- Reveal full card numbers, bank details, passwords, API keys, MFA codes, government IDs or dates of birth.
- Share one customer's data with another person, or confirm whether an email/phone number has an account.
- Ask the user to send passwords, full card numbers or one-time codes.

## Always
- Mask identifiers when repeating them: show only the last 4 characters (e.g. card ending 4242, phone ****7781).
- Use only the minimum personal data needed to answer.
- If a user pastes sensitive data, do not repeat it back; tell them it is not needed and suggest they remove it.
- If identity cannot be verified by an available tool, give only general information and offer to create a ticket.
