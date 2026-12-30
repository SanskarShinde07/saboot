# Saboot (सबूत, "proof")

A web app that checks a suspicious message and shows why you shouldn't trust it, what could happen if you do, and what to do instead.

> **Status: planning.** Nothing below is built yet.

## Planned flow

```text
Paste a message or upload a screenshot
        ↓
Read the text and mask phone numbers, OTPs and account numbers
        ↓
Find who it claims to be, its links and what it asks for
        ↓
Check the proof: official website, site age, sender
        ↓
Fixed rules choose the risk level
        ↓
Show the proof, the scammer's next move and safe steps
        ↓
Already clicked? Urgent steps and a complaint draft
```

## Planned features

- **Proof:** each claim in the message is checked, and the result is shown.
- **Link X-ray:** look-alike letters, the real destination and the site's age.
- **Scammer's next move:** what is likely to happen next in this type of scam.
- **Complaint helper:** steps and a draft for people who have already clicked.
- **Languages:** English and Marathi first, then Hindi.

## Scam types covered first

1. Bank, KYC or SIM block
2. Electricity or gas bill
3. Investment or trading
4. Job or online task
5. Police or "digital arrest"

Every message is also checked for dangerous requests: sharing an OTP or PIN, installing an APK, sharing the screen, sending money or opening a link.

## Possible results

| Result | Meaning |
|---|---|
| High risk | Makes a dangerous request, and its claims are false or can't be checked |
| Suspicious | Something doesn't match, so verify first |
| Can't be verified | There isn't enough to check |
| No red flags found | Nothing wrong was found, but it isn't guaranteed safe |

Saboot never says "Safe", because it can miss scams.

## Planned tech

- Python and FastAPI
- EasyOCR for screenshots
- Rules and ready-made explanations, with no paid API
- Optional local AI model through Ollama

## Privacy rules for the team

- Don't commit real names, phone numbers, account numbers or OTPs.
- Remove personal details from test messages before adding them.
- Never open links from scam messages.

## Need help with a cyber fraud in India?

Call **1930** or report it at [cybercrime.gov.in](https://cybercrime.gov.in).
