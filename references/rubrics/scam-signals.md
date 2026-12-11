# Scam signals rubric

Used by `job scam <id>` (`scripts/jobpilot/scoring/scam.py`) and the `scam-check` skill.
The rules are deterministic and explainable. The model then adds its own judgement
on top, but it never lowers a critical signal.

## Score and risk

- **Score:** the sum of the weights of every triggered signal, capped at 100.
- **Risk:**
  - **high**: the score is 60 or more, **or** any critical signal fired;
  - **medium**: the score is 30–59;
  - **low**: the score is below 30.

A low score is not proof that a posting is genuine. It means none of the rules matched.
Postings copied from other sites, or written in other languages, can slip past the
patterns. That is why the skill always adds judgement.

## Signals

| Signal id | What triggers it | Weight | Critical |
|---|---|---|---|
| `fee_request` | The candidate is told to pay an amount: "you must pay / please pay / pay ₹5000 to confirm", or a named fee (registration, training, joining, processing, document-verification, security, laptop, kit, deposit) **with an amount** such as Rs 1,499, ₹5000, INR 999 or $50. "We pay the visa fee" (the employer pays) and fee words without an amount do not count | 40 | yes |
| `payment_crypto_giftcard` | Payment, deposit or "reimbursement" in Bitcoin, USDT or other crypto, or in gift cards (Google Play, iTunes, Amazon) | 40 | yes |
| `offer_without_interview` | "No interview", "selected without interview", "direct joining", "instant offer", "guaranteed placement", "offer letter is ready", "offer letter sent after payment" | 25 | no |
| `id_documents_early` | Asks for Aadhaar, PAN, passport, SSN, bank account or card details, CVV or an OTP before an interview or offer | 25 | no |
| `messaging_only` | Contact only through WhatsApp or Telegram (for example "Contact HR only on WhatsApp", "Reply on Telegram") | 20 | no |
| `personal_email` | A Gmail, Yahoo, Outlook, Hotmail, Rediffmail, Zoho or similar free-mail address used as the hiring contact. Skipped when the mail domain is the company's own (hr@zoho.com for Zoho) | 20 | no |
| `salary_above_band` | Pay far above the usual band for a role asking 0–2 years (≥ ₹25 L, $200k, €150k, £130k a year and similar) | 15 | no |
| `salary_text_too_good` | "Earn ₹2,000 daily", "unlimited earning", "easy money", "no skills required … earn" | 15 | no |
| `no_verifiable_company` | No company name, or no website, link or job URL to check | 15 | no |
| `domain_mismatch` | An email or link domain whose registrable label is not the company's: it must equal the company name without legal suffixes (`acme`), that name without generic tail words (`infosphere` for Infosphere Global Technologies), its acronym (`tcs` for Tata Consultancy Services), or one of those plus `careers`, `jobs` or `hr`. Job boards, ATS hosts (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Naukri, LinkedIn …) and social profiles (Twitter/X, Facebook, Instagram, YouTube, GitHub) are allowed. `acme-careers-desk.xyz` is flagged | 15 | no |
| `urgency` | Pressure: "limited seats", "within 24 hours", "offer expires today", "pay now", "hurry", "first come first serve" | 10 | no |

"Immediate joiners preferred" is normal in India and is **not** an urgency signal.

## India-specific patterns

These are the most common fake-job patterns reported to Indian job seekers. All of them
map to the signals above:

- **Registration or "security" fees** paid before training, a laptop or an offer letter.
  Real employers and placement through boards such as Naukri never charge the candidate.
  (`fee_request`)
- **WhatsApp-only HR.** The "recruiter" only uses WhatsApp or Telegram, often from a
  number with no company signature, and asks the candidate to move off the job board.
  (`messaging_only`)
- **Fake offer letters.** A polished PDF "offer letter" from a big-brand name, sent
  without any interview and released only after a "document verification" or
  "background check" fee. (`offer_without_interview` + `fee_request`)
- **Aadhaar, PAN and bank details up front**, "for verification", before any
  interview. (`id_documents_early`)
- **Work-from-home data entry, typing or "like and earn" tasks** with daily pay
  promises. (`salary_text_too_good`)
- **Look-alike domains** such as `<brand>-careers-desk.xyz` or `<brand>hr.top`.
  (`domain_mismatch`)
- **Free-mail recruiters** claiming to hire for a large company. (`personal_email`)

## Judgement the rules cannot make

The scam-check skill checks these with the user, and with sources when it can search:

- Does the company exist? Look for a registered entity (MCA in India, Companies House
  in the UK, a state registry in the US), a real website and real employees.
- Is the posting on the company's own careers page or its ATS board?
- Does the recruiter's profile exist and match the company?
- Are the pay and the experience asked plausible for the role and the city?
- Is the process normal: interviews before an offer, no payments, no ID before an offer?

## What to tell the user

- **high:** do not pay, do not share ID or bank details, do not continue on WhatsApp.
  Report the posting on the board where it was found. In India, report cyber fraud at
  cybercrime.gov.in or on the 1930 helpline.
- **medium:** verify the company and recruiter through an independent channel before
  sharing anything.
- **low:** proceed normally, but stay alert if any of the signals appear later in the
  process.
