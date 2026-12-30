# Bargains weekly refresh

The Bargains page is hand-maintained in `deals.json` and rendered by `renderBargains()` in `app.js`. Refresh it at least weekly. Do not invent prices, dates, addresses, or links.

## What belongs on the page

Keep an entry only when a current source states the deal:

- the business website or official promotion page
- a current flyer from the business
- a store-specific ordering page (for example DoorDash) that shows the offer

Remove:

- expired offers
- offers that cannot be verified from a current source
- plain menu listings that are not deals
- generic homepage links when a store-specific page exists

## Required fields

Each object in `deal_sources` must include:

| Field | Rule |
| --- | --- |
| `name` | Business name |
| `category` | `Pizza`, `Restaurant`, `Chicken`, `Grocery`, `Shop`, or `Event` |
| `location` | Town |
| `address` | Street address, not a store number |
| `deal` | What the offer is |
| `price` | Price or discount as stated by the source |
| `url` | Store-specific source link |
| `valid_from` | `YYYY-MM-DD`, or `null` if the start date is unknown |
| `valid_until` | `YYYY-MM-DD`, or `null` if the end date is unknown |
| `schedule` | Recurring wording such as `Every Tuesday`, or `null` |
| `lastVerified` | Date the offer was checked, `YYYY-MM-DD` |
| `notes` | Limits, caps, or “confirm with business” details |
| `phone` / `delivery` | Optional, only if verified |

Set the top-level `updated` field to the refresh date. The page shows that value as **Last updated**.

If the end date is unknown, leave `valid_until` as `null`. Do not write “Ongoing”. The page shows **Confirm with business**.

Do not use placeholder dates such as `2026-01-01`.

## Weekly steps

1. Open `deals.json` and check every current entry against its `url`.
2. Delete expired offers, unverifiable offers, and menu-only listings.
3. Correct wrong prices, fees, addresses, ratings, and links on offers that stay.
4. Search for current Pembina Valley deals: Winkler, Morden, Altona, Carman, Plum Coulee, Manitou, and nearby. Include restaurants, shops, grocery flyers, weekly specials, and holiday sales still running.
5. Add only offers with a reliable current source that states the deal.
6. Set `lastVerified` and `updated` to the refresh date.
7. Confirm `renderBargains()` still hides offers whose `valid_until` is before today in `America/Winnipeg`, and that date labels stay in English: Starts / Ends / Ongoing / Expired / Confirm with business.
8. Open the Bargains page and check desktop and phone widths for console errors, broken images, and horizontal scroll.

## Rendering rules

- “Today” is the calendar date in `America/Winnipeg`, not UTC.
- Offers with a passed `valid_until` are hidden.
- Recurring offers show the `schedule` text.
- Unknown end dates show **Confirm with business**, not **Ongoing**.
- **Ongoing** is reserved for a standing offer whose source states that it continues; do not use it when the end date is simply unknown.
