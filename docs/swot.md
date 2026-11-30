# SWOT Analysis — PillPoint

| Strengths | Weaknesses |
|---|---|
| Covers both customer ordering and pharmacy back office in one system. | New product with no existing users or brand recognition. |
| Role-based access (customer, pharmacist, cashier, admin) with secure auth (email OTP, rate limiting). | In-memory rate limiting only works on a single server process — needs Redis to scale to multiple instances. |
| Prescription upload + pharmacist review built into the order flow. | No native mobile app yet — web only. |
| Low-stock / expiring-batch alerts by email **and** WhatsApp, plus CSV export and search for admins. | Depends on a third-party WhatsApp gateway (WAHA), which must stay configured and online. |

| Opportunities | Threats |
|---|---|
| Independent pharmacies in Kazakhstan currently use paper/Excel — a ready system is cheaper than building their own. | Large chains (Europharma) or super-apps (Kaspi) could add the same back-office features. |
| Can expand into multi-pharmacy / chain support later. | Regulatory requirements for selling prescription medicine online can change. |
| WhatsApp notifications fit how Kazakhstani users already communicate, unlike email-only competitors. | WhatsApp Business API / WAHA policy changes could break the notification channel. |
