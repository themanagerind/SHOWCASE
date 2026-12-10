# PROJECT: SHOWCASE — Online storefront platform for offline retailers in India

> Is file ko AI coding tool (Claude Code, Cursor, etc.) ko do aur bolo: "SPEC.md padho aur sirf step N banao."
> Business rule badalna ho to yahin edit karo.

## 1. Overview

Build "Showcase", a PWA (Progressive Web App) that helps offline/brick-and-mortar retailers in India establish an online presence. Each retailer gets their own storefront page where they list their best products. Customers join a retailer via a shared link/QR, the retailer is auto-added to the customer's favourites, and customers can chat on WhatsApp, book products with a partial advance payment (to be collected at the shop), or order online with courier delivery.

Revenue model: SUBSCRIPTION ONLY. No commission. There is NO free plan.

## 2. Tech Stack

- Backend: FastAPI (Python), SQLAlchemy 2.x, Alembic migrations, Pydantic v2
- Database: PostgreSQL with PostGIS extension
- Background jobs: Celery + Redis (booking timers, reminders, subscription lifecycle)
- Auth: Phone number + OTP login (no passwords), JWT access/refresh tokens. **Sessions (owner decision 2026-10-18):** one session per device/browser; logout ends the session on the server immediately (access tokens carry the session id and are checked on every request); users see their logged-in devices in Profile and can log out one device or all other devices; customers/retailers stay logged in while they use the app and are logged out after 30 days without use; admins are logged out 12 hours after login even if active (`ADMIN_SESSION_HOURS`).
- Frontend: Next.js (React) configured as a PWA (service worker, manifest, Add to Home Screen, push notifications), mobile-first, multilingual (English default; see §8)
- Payments: Retailer's own payment link/UPI (no platform split); Razorpay (Orders + Checkout, webhook-verified) for retailer plan billing — UPI autopay/Subscriptions can be added later behind the same gateway interface; admin can also record offline payments
- Courier: Aggregator integration (Shiprocket/Delhivery etc.) behind an abstract CourierService interface
- Media: S3-compatible storage / Cloudinary with image compression

## 3. User Roles

1. **Customer**: browses nearby shops, joins shops, favourites, books, orders, rates.
2. **Retailer**: manages shop profile, products, customers, bookings, wallet, analytics, leads.
3. **Platform Admin**: manages retailers, plans, trials, pricing, offers, grace periods, couriers, disputes.

**Name on screen: "Partner" (owner decision 2026-12-08).** Everywhere a person reads it, a retailer / shop owner is called **Partner** (Hindi and Marathi पार्टनर, Gujarati પાર્ટનર, Bengali পার্টনার, Kannada ಪಾರ್ಟ್ನರ್, Telugu పార్టనర్, Odia ପାର୍ଟନର): admin tab and list "Partners", "Make Partner" / "Remove Partner role", plans, rewards, reviews, approvals, signup and login messages, About page, and admin-facing error messages. Code, URLs (`/retailer`, `/admin/retailers`), API paths, error codes, audit action names and database names stay "retailer"; this SPEC also keeps "retailer" as the technical term.

**Partner types (owner decisions 2026-12-08).**
- Built-in types: **Product**, **Services**, **Manufacturer** (shown in all 8 languages). A Partner has **exactly one** type and **chooses it themselves** (required dropdown in the shop form; `partner_type_id`, list from `GET /retailers/partner-types`).
- Shops from before this decision start with **no type**; their dashboard asks once ("Tell us what kind of Partner you are") until they choose.
- **Only a SUPER_ADMIN adds, renames or hides types** (Admin → Settings → Partner types; audited `partner_type_added` / `partner_type_changed`). There is **no delete**. A hidden type is not offered for new choices, but a Partner who already has it keeps it. A new or renamed type has **one name shown in every language**; renaming a built-in type ends its translation. Names are 2–40 characters, unique ignoring case; at most 50 types.
- A SUPER_ADMIN can change a shop's type on the shop's admin page (audited `partner_type_set`). SUPPORT can only view.
- The admin Partners list shows each shop's type and **filters by type** (or "Type not chosen").
- **Customers never see the type**; booking, products, plans and visibility do not depend on it.

**Accounts (owner decisions 2026-12-06).** Customer and retailer data live in separate accounts, even with the same phone number; their data never mix (`users.phone` is unique per `account_type` CUSTOMER / RETAILER).
- **One login and signup for everyone.** Home shows the logo in the centre with **Login** and **Sign up** below and no header links (only the language choice); a logged-in person goes straight to their dashboard (on the test server — TEST MODE — the home page stays and shows "Go to my dashboard" and "Logout" instead; owner request 2026-12-07). Everyone, shop owners too, signs up as a normal user (CUSTOMER account; new users fill in the profile) and gets the **user dashboard** (`/dashboard`: nearby shops, favourites, bookings, wallet, marketplace, profile). The server picks the account at login: a retailer → retailer dashboard (shop form on first login), an admin → `/admin`, everyone else → user dashboard. `/retailer/login` only redirects to `/login`; the app no longer chooses the account (`account_type` in the OTP request is ignored).
- **Only a SUPER_ADMIN makes a user a retailer** (Admin → Users → a user → "Make retailer", with a confirm; audited `retailer_granted`). The person is then **only a retailer**: login opens the RETAILER account (`users.retailer_granted_at` set); the customer data (points, history) stays saved but is not used. Their old sessions end. Refused while the user is an admin, has an open (RESERVED) booking or has an item on sale in the marketplace; wallet points only show a warning. There is no request button for users: they contact SHOWCASE.
- The retailer fills in the shop details on first login; the shop is then **ready but not online** (PENDING) until the SUPER_ADMIN switches **Go live ON** (Admin → "Go live" list, or the shop's page). The free trial starts on the first Go live. While waiting the retailer can edit details and add products within BASIC limits (5); no plan purchase. The SUPER_ADMIN can switch **Go live OFF and ON any time** (OFF = hidden again, nothing deleted; audited `shop_live_on` / `shop_live_off`); reject with a reason stays possible for a waiting shop.
- The SUPER_ADMIN can **take the role back** ("Remove retailer role", audited `retailer_revoked`): the shop becomes SUSPENDED (hidden, nothing deleted), sessions end, and the person logs in as a normal user again. Making them a retailer again brings the same shop back, waiting for Go live.
- The retailer account has only the shop: no wallet, bookings, favourites, profile or marketplace (`customer_account_only`). The customer account has no shop (`retailer_account_only`). The admin role belongs to the customer account.
- Customers who are not THE-MANAGER members sign up directly on Showcase.
- "Your own shop" (no joining, reviewing, booking or rewards at it) means a shop whose account has the same phone number.
- **Old flow (before these decisions).** Shops created earlier through the separate shop-owner signup may still be PENDING/REJECTED: the "Shop approvals" list stays for them (approve / reject with reason / resubmit, audited `shop_approved`, `shop_rejected`; only SUPER_ADMIN decides; the trial starts on approval). Existing shop accounts keep working (migration `0018`).

## 4. Core Features

### 4.1 Retailer Storefront

- Own page at `/{slug}` with: shop name, photos, category, full address, pincode, city, map location (lat/lng), timings, phone, WhatsApp number, payment link, rating summary.
- Retailer can add their WhatsApp number; customers get a "Chat on WhatsApp" button (`wa.me` deep link).
- Retailer gets a unique shareable link and downloadable QR code.

### 4.2a Retailer Photos (owner decision 2026-12-06)

- Retailers upload shop photos (dashboard "Shop photos" card) and product photos (product form) from the phone camera or gallery. JPEG, PNG or WebP.
- **Compression**: the phone first shrinks each photo (longest side 1600 px, under 900 KB JPEG). The server checks it is a real image (max 1 MB body), re-encodes it as JPEG (quality 82, max 1600 px), which removes hidden data (EXIF: GPS location, phone model). Example: a 2.6 MB 4000×3000 photo is stored as ~400 KB.
- **Photo limit per plan** (`max_photos`, per product and for the shop): BASIC 2, PRO 4, PREMIUM 8. The SUPER_ADMIN can change it (1–10) on Admin → Plans. A shop with no live plan (waiting for Go live, or expired) uses the BASIC limit.
- After a plan downgrade or a lower limit nothing is deleted: customers see only the first `max_photos` photos; the retailer still sees all and must remove extras before saving more.
- A shop or product may use only photos uploaded by that same shop; the first photo is the main photo. Upload is limited to 60 per hour per shop. Only photos uploaded to SHOWCASE are accepted; links to other websites are refused, and old ones saved earlier are not shown to anyone (audit P5-03: the other website would see who opens the page).
- Unused uploads (audit P7-01): a daily job (03:55 UTC) deletes an upload that is at least a day old and used neither by the shop nor by any of its products (hidden and removed products count as using it).

### 4.2 Customer Onboarding via Retailer Link

- Retailer sends their store link to any customer (WhatsApp share).
- Customer signs up (phone OTP) through that link, and the retailer is automatically added to the customer's Favourites list. Store the source (`LINK` / `QR`).
- Each retailer has their own customer list (`retailer_customers`).
- Joining is idempotent: re-joining keeps the original source. Only shops with a TRIAL/ACTIVE/GRACE subscription can be joined; a retailer cannot join their own shop.
- Removing a shop from favourites does NOT remove the customer from that retailer's customer list (marked "not favourite"); removal from the list happens only when the customer deletes their account (DPDP).
- At signup the customer gives name, pincode, city, language and an optional, unticked-by-default consent "shops I join may contact me". The retailer sees the customer's full phone number ONLY with this consent; otherwise it is masked (e.g. `91XXXXXX89`). Consent can be withdrawn any time (its timestamp is cleared).
- The same consent rule applies wherever a retailer sees a customer's number (customer list and bookings): full number only with consent, masked otherwise (security audit 2026-10-18).

### 4.3 Product Listing and Weekly Slot-Swap Rule

- Retailers list only their "best products" (limited by plan).
- **Plan limits**:
  - BASIC: max 5 active products, visible only in the retailer's own PINCODE area
  - PRO: max 20 active products, visible across the whole CITY
  - PREMIUM: unlimited products, visible ALL INDIA
- **Weekly slot-swap (Option A)**: A retailer may swap/change their product set ONCE per week. In a swap action they can replace as many of their slots as they want in one go. After a swap, the product set is LOCKED for 7 days (`products_locked_until`). During the lock, retailers CANNOT add/remove/replace products, but CAN still edit price, stock, photos, and description of existing products. Premium plan: no lock (change anytime).
- Plan limits are stored in `plans.features` JSONB, e.g.:

```json
{
  "max_products": 5,
  "weekly_swap": true,
  "visibility_scope": "PINCODE",
  "analytics": false,
  "ml_leads": false,
  "broadcast": false,
  "courier": true
}
```

(`max_products: null` = unlimited; `visibility_scope`: PINCODE | CITY | INDIA; `max_photos`: see 4.2a)

- **Swap clarifications (approved):**
  - First-time listing is free: until the retailer's first swap, they may fill empty slots (up to the plan limit) with no lock. After that, any add/remove/replace is a swap and starts the 7-day lock.
  - Hiding/deactivating a product counts as a "remove" (blocked during lock). Setting stock to 0 is a stock edit (allowed).
  - During the lock, product name and category cannot be changed (that would effectively replace the product); outside the lock they can be edited without counting as a swap.
  - Plan downgrade with too many active products (e.g. PRO 20 → BASIC 5): the retailer chooses which products stay active; until they do, only the most recently activated N products are shown publicly. This does not count as a swap.
- One phone number = one retailer shop. The same user may also be a customer of other shops.
- Seed plan prices (admin-editable, GST-inclusive): monthly BASIC ₹199, PRO ₹399, PREMIUM ₹999; yearly ("4 months free", ~33% off) BASIC ₹1,599, PRO ₹3,199, PREMIUM ₹7,999.

### 4.4 Booking / Reservation with Wallet Points (core rule)

> Changed by owner on 2026-10-17: bookings use ONLY wallet points. There is no real-money advance, no UPI advance, no 8-hour refund window and no store credit.

- Every product has a mandatory wallet discount (`wallet_discount_paise`, > 0 and ≤ price), set by the retailer together with the price.
- To reserve a product, the customer must have at least that product's discount in their Showcase wallet (§4.5). No balance → cannot reserve.
- On reservation, exactly the discount amount is deducted from the customer's wallet immediately.
- The app sends the discount the customer saw; if the retailer has changed it since, the reservation is refused (`discount_changed`) and the page shows the new price, so a customer is never charged points they did not agree to.
- Points deducted for a booking are NEVER returned to the customer.
- **Booking state machine**:
  - `RESERVED → PURCHASED`: customer buys the product at the shop and **the CUSTOMER confirms it by tapping "I bought it" in their app** (owner decision 2026-10-18; no code, and the retailer cannot mark a booking purchased — this prevents retailers claiming points for sales that did not happen). The booking's points become the purchase discount (not deducted again): customer pays price − discount at the shop, and the points are credited to the retailer's wallet.
  - `RESERVED → FORFEITED`: customer does not buy. The points disappear (credited to nobody), but the full record stays visible to customer, retailer and admin.
  - `RESERVED → CANCELLED_BY_RETAILER`: retailer cannot honour the booking (e.g. out of stock). The points ARE returned to the customer's wallet (the customer did nothing wrong).
  - `RESERVED → CANCELLED_BY_CUSTOMER`: only when the customer deletes their account (§4.14); points returned to the (frozen) wallet, stock released.
- A reservation is valid for **24 hours** from creation. If not PURCHASED by then, a Celery job marks it FORFEITED (idempotent; the boundary is exact: at 24h 00m it is forfeited).
- A reservation holds 1 unit of stock (per quantity booked); stock is released on FORFEITED or CANCELLED_BY_RETAILER, and consumed on PURCHASED. No stock → cannot reserve.
- The platform never handles the shop payment.
- One booking = 1 unit. A customer may hold **multiple bookings, including several of the same product** (owner decision 2026-10-18); each booking deducts its own points and holds its own unit of stock.
- **Booking limits per customer** (owner OK 2026-12-06, audit P3-02): at most **2 open bookings of one product**, **5 open bookings in one shop**, and **20 bookings in any 24 hours** (all statuses). "Open" = RESERVED and not yet past `expires_at`. Codes `booking_limit_product` / `booking_limit_shop` / `booking_limit_day`; nothing is deducted when refused. The booking endpoint also allows only 30 attempts per hour per account (429).
- **In-shop purchase without a prior booking** uses the same flow: at the counter the customer taps "Use wallet discount" (creates the booking) and then "I bought it" (owner decision 2026-10-18).
- The forfeit job runs every 5 minutes.
- Only an online shop (Go live ON = APPROVED, not deleted) with a live plan takes new bookings or discount requests (§4.4a); Go live OFF / suspended → `shop_not_live` / `shop_not_approved`. Bookings already made can still be confirmed or cancelled (audit P3-01, 2026-12-06).

### 4.4a Wallet discount on items that are not listed online (owner decision 2026-10-18)

- Retailers list only some products online; a customer may buy something else in the shop. Whether to give a wallet discount on such an item, and how much, is **the retailer's choice**.
- Flow: the retailer enters the customer's mobile number, the discount amount and a short note (e.g. "school bag") → the customer gets a request in the app ("Sharma Electronics offers ₹100 off") → the customer taps **Confirm** (or Decline) → the amount moves from the customer's wallet to the retailer's wallet, recorded in the ledger. Without the customer's confirmation nothing is deducted.
- A request expires after 30 minutes. If the customer has fewer points than the amount, it cannot be confirmed (the retailer is not shown the customer's balance).
- Like product discounts, these points count towards retailer reward offers (§4.5).
- Abuse limits (security audit 2026-10-18): the retailer sees only a short name ("Priya S.") for the number they typed, at most one waiting request per customer per shop, and at most 30 requests per shop per hour.

### 4.5 Wallets and Points Ledger

- **Customer wallet**: filled only by redeeming THE-MANAGER codes (§4.11); full code value is credited. Spent on reservations and purchases (product discount). Balance shown in the app.
- **Retailer wallet**: receives the discount points of every completed purchase (including purchases that started as a booking) and of confirmed discounts on unlisted items (§4.4a).
- 1 point = 1 paisa internally, displayed as ₹. Integers only.
- Every movement (code redeemed, reservation deduction, purchase discount transfer, forfeit, admin reset) is an append-only ledger entry; a wallet's balance always equals the sum of its ledger entries and can never go negative.
- **Retailer reward offers (Platform Owner / admin)**: admin can create an offer for a period (e.g. a week or month): "every retailer who collects ≥ X points in this period gets Y% of their total wallet balance as cash". At the end of the period the system lists qualifying retailers and their payout; the cash is paid by the platform owner outside the app and recorded (who, amount, date, reference). After the payout, the participating retailers' wallet balances are reset to 0 via ledger entries (history kept).
- Retailers must ACCEPT (opt in to) an offer to participate. Only opted-in retailers who qualify and receive the payout have their wallet reset to 0; everyone else keeps their balance.
- Reward offer details (owner decisions 2026-10-18):
  - Only one offer at a time: offer periods may not overlap (so the same points can never earn cash twice). Created / cancelled by SUPER_ADMIN only; a cancelled offer pays nothing. An offer with recorded payouts cannot be cancelled.
  - "Points collected in the period" = points the retailer RECEIVED between start and end: completed purchases (BOOKING_PURCHASED) + confirmed discounts on unlisted items (SHOP_DISCOUNT_RECEIVED). Points from the whole period count, even if the retailer joined mid-way.
  - Joining needs a live plan (TRIAL/ACTIVE/GRACE); join or leave any time until the offer ends. If the plan expires before the end, a qualifying retailer is still paid.
  - Qualifies when collected points ≥ threshold (exact threshold qualifies).
  - Payout is based on the wallet balance AT THE END of the offer (not the day the cash is paid): payout = floor(balance_at_end × percent). Percent is stored in basis points (2000 = 20%).
  - When the payout is recorded (amount, date, reference — SUPER_ADMIN or SUPPORT, after the offer ends, once per retailer per offer), exactly balance_at_end points are deducted from the retailer wallet (REWARD_RESET). Points earned after the offer ended stay; with no new points the wallet becomes 0.

### 4.6 Online Orders and Courier

- Customer can order a product for delivery (full payment + shipping charge).
- Courier handled by the platform via aggregators (Delhivery and others): pincode serviceability, rate check, create shipment, AWB, label, tracking webhook updates.
- Abstract `CourierService` interface so providers can be swapped. Platform may add a shipping markup (configurable).

### 4.7 Ratings

- Customers can rate retailers (1-5 + optional comment), only after a completed purchase (booking PURCHASED or delivered order). One review per transaction. Retailer can view, and flag abusive reviews to admin.
- Owner decisions (2026-10-18):
  - A confirmed wallet discount on an unlisted item (§4.4a) is also a purchase and can be rated.
  - A purchase can be rated within 30 days; the customer may change their rating/comment within the same 30 days.
  - Public name on a review: first name + initial of the last name ("Ravi V."); the phone number is never shown.
  - Retailer flags an abusive review with a reason; an admin (any role) either HIDES it (removed from the page and from the average) or KEEPS it. The retailer cannot hide reviews and cannot reply (reply may come later).
  - `rating_avg` / `rating_count` count only visible reviews and drive discovery ranking.

### 4.8 Location-based Discovery

- Use PostGIS: `retailers.location GEOGRAPHY(Point,4326)` with GiST index.
- Customers see nearby retailers based on their location (browser Geolocation). Default radius 5 km; the customer can increase the radius from Settings.
- **Without location there are no suggestions on "Shops near you"** (owner decisions 2026-12-07): if the browser location is blocked or not available, the page shows "Turn on location to see shops near you" (how to allow it + Try again) and no nearby or pincode list, no radius and no product tab; the customer's **favourite shops still show**. **Shop search by name or category still works** (from 2 letters; results follow the normal visibility rules for the customer's profile pincode/city; a logged-out visitor without location is asked to allow location or log in and add pincode/city). Only the browser's own permission popup is used. The shop's direct link/QR, favourites, bookings, wallet, profile and the marketplace are not blocked. The API keeps its pincode/city fallback (§11) for other callers.
- Discovery query must combine: subscription status, plan `visibility_scope`, and customer's radius. Rules:
  - Status in (TRIAL, ACTIVE, GRACE) only
  - INDIA scope: visible anywhere (within radius filter if customer set one); CITY scope: same city as customer; PINCODE scope: same pincode as customer
- Ranking: distance first, then rating; plan priority only as a tie-break. Distance is compared in **rings**: the customer's radius is split into 6 equal concentric rings (5 km → rings of ~833 m). Shops are ordered by ring, then rating (high first), then plan priority, then exact distance.
- The customer's pincode and city come from their PROFILE (entered by the customer). GPS (browser location) is used only to measure distance and apply the radius. Radius options: 2, 5, 10, 25, 50 km (default 5), saved in the profile.
- Without GPS: no radius/distance. PINCODE-scope shops in the customer's pincode and CITY/INDIA-scope shops in the customer's city are shown, ordered by rating then plan priority. Without GPS and without pincode/city, the customer is asked for location or to complete the profile.
- Logged-out visitors can browse discovery with GPS; they see shops whose scope matches the pincode/city they pass (otherwise INDIA-scope only).
- **Shops near you page (owner decision 2026-12-06)**: a logged-in customer first sees "My favourite shops" (only shops open on Showcase now), then "Shops within N km" (default 5 km; 2/10/25/50 can be chosen) without repeating the favourites. Guests have no favourites, so they see the nearby list straight away.
- **Shop search**: one box finds shops by part of the shop name or the category, any case (e.g. "gupta", "kirana", "fashion"); the shop's web address (slug) is also matched, so English typing finds a shop whose name is in Hindi script. Same radius and visibility rules as above. While searching, the favourites section is hidden and only results are shown. The Products tab (4.8a) is unchanged.

### 4.8a Product Search (owner decision 2026-10-17)

- Customers (logged in or not) can search PRODUCTS by name/category across shops, in Hindi or English, tolerant to small spelling mistakes (`pg_trgm`).
- Who appears in product search:
  - **PREMIUM** retailers' products: **all India**, no radius limit — the main benefit of PREMIUM.
  - **PRO** retailers' products: only in the customer's city AND within the customer's radius (without GPS: customer's city).
  - **BASIC** retailers' products: NOT in product search (they remain visible on the shop page and shop discovery).
  - Only live subscriptions (TRIAL/ACTIVE/GRACE), active non-deleted products, and after a downgrade only the products the public shop page shows.
- Ranking: text match first (name starts with the query → name contains it → spelling-tolerant match), then distance ring (radius / 6; shops beyond the radius come after, nearest first), then shop rating, then plan priority. Without GPS: text match, then the customer's own city first, then rating, then plan.

### 4.9 Retailer Analytics (plan-gated)

- Event tracking table `shop_events (id, retailer_id, customer_id nullable, anon_id, event_type[shop_view, product_view, favourite_add, whatsapp_click, call_click, booking_start, booking_confirmed], meta JSONB, lat, lng, created_at)`.
- Dashboard: daily/weekly/monthly visitors, unique vs repeat, top products, WhatsApp/call clicks, booking conversion.
- Owner decisions (2026-10-18):
  - favourite_add, booking_start (reservation) and booking_confirmed ("I bought it") are recorded by the backend itself; shop_view, product_view, whatsapp_click and call_click come from the browser with a random per-browser id (`anon_id`), or the customer id when logged in.
  - The retailer's own visits are not counted; the same browser/customer is counted once per 30 minutes for each event type (views and WhatsApp/call clicks) at a shop; rate limits per browser and per IP against spam (security audit 2026-10-18).
  - Location is NOT stored for now (lat/lng stay empty; DPDP minimal data).
  - Full dashboard for plans with `analytics` (PRO, PREMIUM): last 7 / 30 / 90 days — daily visitors chart, new vs repeat visitors, top viewed products, WhatsApp / call clicks, booking conversion (started → bought). BASIC sees only "X people viewed your shop in the last 7 days" with an upgrade note.
  - Raw events are kept 13 months, then deleted automatically.

### 4.10 Lead Generation (PRO and PREMIUM)

- Stage 1 (rule-based scoring): score = product_views*1 + favourite*3 + whatsapp/call click*5 + repeat_visits*2; "hot lead" above a threshold. Show retailer: "Customer X viewed your product Y 3 times".
- **Stage 1 decisions (owner, 2026-12-05) — built:**
  - Window: the last 30 days. A lead at score **10 or more**. Repeat visits = different IST days with any activity at the shop, minus the first day. Favourite counts once.
  - Only signed-in customers with "retailer may contact me" consent are scored and shown; browser-only visitors never become leads.
  - The retailer sees name, phone and the reason (top product + views, favourite, WhatsApp/call taps, visit days), with WhatsApp and Call buttons. Plans: PRO and PREMIUM (`ml_leads` true); BASIC sees an upgrade note.
  - Refreshed when the retailer opens Leads and nightly (04:10 UTC job). Retailer status NEW / CONTACTED / CONVERTED / DISMISSED is never overwritten; a NEW lead whose score drops below 10 is removed, a handled lead stays as the retailer's record. DISMISSED leads are hidden from the main list.
  - A customer's leads are deleted at every shop the moment they withdraw consent; all leads of a shop are deleted when it loses the feature (expired subscription or plan without leads).
- Stage 2 (ML, once enough data): XGBoost/LogisticRegression predicting booking probability per (customer, retailer). Design `ml/` module with training script, scoring service, and a `leads` table (`retailer_id, customer_id, score, reason, status`).
- Only generate/share leads for customers who gave consent at signup ("retailer may contact me"). Comply with India's DPDP Act 2023 (consent, data deletion, minimal data).

### 4.11 THE-MANAGER wallet redemption (external integration)

- THE-MANAGER (sister society-management product): a resident transfers wallet points to the Platform Owner's Master Wallet there and receives an 8-character code. Showcase verifies the code with one server-to-server call:
  - `POST {THE_MANAGER_BASE_URL}/api/v1/wallet-redemptions/verify`
  - Header: `X-Store-Api-Key: <shared secret>` (only auth; no OAuth/JWT/session). Body (JSON, NOT headers): `{"code": "AB3DEFGH", "request_id": "showcase-redeem-<uuid>"}`
  - `code`: send exactly as the customer typed it (THE-MANAGER normalises case/whitespace).
  - `request_id` (string, max 100 chars, always sent): ONE id per redemption attempt, stored in Showcase before the call. On timeout / no response, retry with the SAME `request_id` → THE-MANAGER replays the original `200`. Never generate a new id for the same attempt. A different or missing `request_id` on a used code → `409`.
  - Success `200`: `{"amount_paise": 15000, "used_at": "2026-10-17T16:43:31.530385+00:00"}` — `amount_paise` is an integer; never parse it as float.
  - Errors: `401` key missing/wrong (config problem, not shown to customer as "invalid code"), `404` code doesn't exist → "invalid code", `409` already redeemed → no points credited, `503` integration not live on THE-MANAGER side.
- No database access and no resident/society data is shared — only `amount_paise` and `used_at`.
- Shared secret lives only in `.env` (`THE_MANAGER_API_KEY`, same value as THE-MANAGER's `ECOM_STORE_API_KEY`), never in git.
- **Business rules (decided):**
  - The CUSTOMER enters the code in the Showcase customer app. The FULL redeemed amount is credited to the customer's Showcase wallet as points (1 point = 1 paisa internally, shown as ₹).
  - The RETAILER sets a wallet discount (fixed ₹ amount) on each product, together with its price. The discount must not exceed the price.
  - On a full-payment purchase (online order, or in-shop purchase), the product's discount is deducted from the customer's wallet and credited to the retailer's Showcase wallet; the customer pays price − discount. The rest of the customer's points stay in their wallet.
  - The discount is the retailer's cost. Showcase records every wallet movement in an immutable ledger; no real money moves through the platform.
  - Wallet + code redemption is built in step 6 (bookings need it); purchase-by-order uses it in step 9.
- Booking uses points only (§4.4); retailer points are used for reward offers (§4.5).
- Customer with fewer points than the product's discount: the purchase is still allowed, but with NO discount (full price, no points deducted, no partial use). Any concession the retailer gives in that case is their own decision outside the app and is not recorded in wallets. (Reservations still require the full discount in points, §4.4.)

### 4.12 THE-MANAGER → Showcase resident signup prefill (design APPROVED 2026-10-18 — Showcase side built)

- THE-MANAGER's Resident dashboard gets a "Shop Now" button that opens Showcase with a one-time prefill token. **No SSO**: the resident still verifies their mobile with OTP on Showcase; the THE-MANAGER session is never shared. Customers arriving directly keep the normal signup.
- Prefill only saves typing: name, mobile, email (optional), society address (name, city, state, pincode), flat number + floor. The resident reviews/edits before saving; nothing is auto-submitted.
- The token is verified by the Showcase BACKEND with THE-MANAGER using the shared store key, is short-lived and single-use (replay-safe).
- Approved decisions: opaque random token (no data in the URL) redeemed server-to-server; name/address/flat revealed only after OTP for the same mobile; token valid 5 minutes, single use; landing URL `/welcome?prefill=`; address/flat/society saved to the profile only if the resident saves the form; **email is not stored** (no use for it yet, DPDP minimal data).
- Build order: after step 5 (owner decision). Contract for THE-MANAGER: `docs/integrations/the-manager-prefill.md`.
- Build details (owner decisions 2026-10-18):
  - `signup_source` (DIRECT | THE_MANAGER) is set to THE_MANAGER only for an account created through the prefill flow; an existing customer keeps their first source.
  - Society pincode/city fill the customer's pincode/city (used by discovery) only when those are empty; after saving, the resident lands on Discover (nearby shops).
  - `/prefill/start` is limited to 20 attempts per hour per IP (token guessing). `/welcome` without a token goes to the normal login.
  - A resident can always sign up directly with OTP; the account is identified by the mobile number, so a later "Shop Now" opens the same account and only fills empty fields.

### 4.13 Community Marketplace — used items between people (design APPROVED 2026-12-05; built as 9a listings, 9b WhatsApp contact, 9c safety)

People (not businesses) buy and sell their own used items. Showcase only connects buyer and seller; it never handles payment or delivery.

- **Rules changed by the owner on 2026-12-06 (these win over anything below that says otherwise):**
  - **Customer accounts only (updated 2026-12-06 with the separate accounts in §3).** The marketplace is used from the customer account; a retailer account cannot open it (`customer_account_only`). A person who also has a shop may still sell from their customer account. (This replaces the earlier "shop owners cannot sell" rule.)
  - **At most 5 active items at a time** (unchanged).
  - **One photo per item** (required). An item has exactly one photo.
  - **An item leaves with its photo.** Removed by the seller → item and photo deleted. Marked sold → photo deleted, and only a bare record stays so the profile can show "items sold". After **30 days** → item and photo deleted by the nightly job (03:45 UTC); there is **no renewal**, the seller lists it again with a photo. Until the job runs, an expired item is shown to nobody.
  - "My listings" shows only active items.
  - **No wallet points in the marketplace**: no listing, buying or reservation with points. Wallet points are only for products in Showcase shops (§4.4).

- **Who can sell**: any OTP-verified user without a Showcase shop (owner decision 2026-12-06; earlier a retailer could sell personal items). Every account has at most **5 active listings** at a time (personal use, not a dealer business).
- **Listing**: title, category, price, condition (like new / good / fair), one photo, area (locality + city). The exact address is never shown. A listing is deleted after 30 days (no renewal); the seller can mark it "Sold" before that. Free — no fees or paid boosts (owner decision).
- **Listing details (owner decision 2026-12-05)**: **required** — title, price, one photo, condition. **Everything else is optional**, including category (not chosen = "Other"):
  - brand (≤ 40 chars), model (≤ 60), year bought (this year back to 30 years), bill available? (yes/no; a bill is never required), warranty left? (yes/no), fixed price or negotiable;
  - extra fields only for some categories — Mobiles & tablets: storage (8 GB–1 TB), RAM (1–16 GB); Cars & bikes: kilometres driven (0–10,00,000), fuel (petrol/diesel/CNG/electric), owner (1st/2nd/3rd or more); Furniture: material (wood/metal/plastic/other); Fashion: size (≤ 20 chars);
  - a field of another category or a wrong value is refused (never cut or guessed); changing the category clears the old category's extras;
  - buyers see a "Details" box with only the filled fields, and "Negotiable"/"Fixed price" next to the price; search also matches brand and model;
  - seller location stays as before: area + city + approximate distance only.
- **Profiles (seller and buyer)**: everyone can see the name, photo, area/city, member since, number of items sold/bought, and rating. **Never shown on a profile or listing**: mobile number, flat/house address, floor, email (DPDP: only what a deal needs). The seller's number reaches a buyer only through the WhatsApp button below, which the seller controls.
- **Talking — WhatsApp, no in-app chat (owner decision 2026-12-05, replaces the earlier in-app chat design)**:
  - The listing page has a **"Chat on WhatsApp"** button directly below the photos. It opens WhatsApp (`wa.me`) to the seller's **login phone number** with a ready message in the buyer's language: "Hi, I saw your "<title>" (<price>) on Showcase. Is it still available?".
  - The **seller chooses** per listing: "Show a Chat on WhatsApp button" (default **on**), in the listing form, changeable any time. When off, buyers see "This seller has not shared a WhatsApp contact for this item".
  - The number is never in listing, search or profile data. The app asks the server for it only when a signed-in buyer taps the button (`POST /market/listings/{id}/whatsapp`), at most **30 a day per person**, so numbers cannot be collected in bulk.
  - No button on your own listing, or on a sold, expired or removed one.
  - Showcase keeps no chat messages; what is said on WhatsApp stays between the two people.
- **Search**: radius search like Discover (PostGIS), category filter, and a "My society only" filter for people whose profile has a society name.
- **Safety**:
  - report a listing or user; admin report queue;
  - a list of items that may not be listed (weapons, medicines, alcohol, tobacco, stolen or counterfeit goods, live animals);
  - rate limit on opening sellers' WhatsApp numbers (30 a day, step 9b);
  - safety tips in the app ("never pay in advance, see the item before paying").
- After a deal, buyer and seller may rate each other (can come in a later step).
- Build order: step 9, before courier (owner decision 2026-12-05). Detailed screens and API are planned before coding, per §13.
- **Build details (owner decisions 2026-12-05)**:
  - Entry: a "Community Marketplace" card at the bottom of the user's home (Nearby) screen and of the profile screen. Only a user account sells; the listing never shows a shop's name, logo or plan.
  - **Location**: when adding a product the app asks for location permission; a listing cannot be posted without it. The point is stored rounded to about 100 m and is never shown — buyers see only the area name and an approximate distance ("~2 km", "< 1 km").
  - **Distance**: the buyer chooses the search radius from 2 / 5 / 10 / 20 / 30 km (starts at 10 km). **30 km is the maximum**: a product is never shown to anyone farther than 30 km. Without the buyer's location, listings in the city of their profile are shown.
  - **Photos**: one per listing, uploaded from the phone. The app shrinks each photo before upload (≤ 1 MB); the server accepts only JPEG/PNG/WebP, re-saves it as JPEG and removes hidden data such as the phone's GPS (EXIF). The same upload sets the optional profile photo. Photos are stored in the database (no separate file server). Photos never attached to a listing or profile are deleted after a day. Uploads are limited to 30 per hour per user.
  - **Categories** (fixed list): Mobiles & tablets, Electronics & appliances, Furniture, Home & kitchen, Books & study, Kids & toys, Sports & fitness, Fashion, Bicycles, Cars & bikes, Other. Price ₹0 is allowed and shown as "Free".
  - The public profile shows the full name as the user saved it, the photo, city, member since, number of items sold/bought and active listings. A user must have a name in their profile before listing.
  - Search sorts by newest by default (also nearest, price low→high, high→low); own listings are not shown in search (they are in "My listings"). Sold, expired and removed items are visible to nobody, the seller included.
  - Seller actions: edit (title, description, category, price, condition, photo; not location), mark Sold, remove. No renewal: expired items are deleted and listed again (owner decision 2026-12-06).

### 4.14 Privacy rights — DPDP Act 2023 (owner decisions 2026-12-06, audit P6-01)

- **Where** (owner request 2026-12-10): **inside the privacy policy** (`/privacy`, section "Your rights", anchor `#rights`), reached from the **"Privacy" link in the footer of every page** (and on the login screen); **nothing on the profile screen**. A logged-in customer sees "Download my data" and a small "Delete my account" text link there; a logged-out visitor sees "Log in to download your data or delete your account" (back to `/privacy#rights` after login); a Partner (shop) account sees that shop deletion is asked from the shop dashboard. The old `/profile/privacy` link opens `/privacy#rights`. The "Your rights" text says the buttons are right below. One extra tap and one "talk to us first" step are allowed; hiding the option, more steps, forced reasons or "call to delete" are not (DPDP s.6(4), CCPA dark-pattern guidelines 2023).
- **"Is something wrong?" step** before deleting: offers WhatsApp/call to SHOWCASE support (admin Settings → "Customer support", `support` setting: whatsapp, phone; buttons hidden when empty; public via `GET /legal`), shows points and open bookings and the 120-day rule, then "Keep my account" or "Continue to delete" → type DELETE.
- **Download my data** (Privacy policy → Your rights): `GET /customers/me/export` gives one JSON file with everything kept about the person: account, profile/address/location, consent, shops joined, bookings, shop discounts, wallet balance and entries, code redemptions (masked code), reviews, marketplace items, logins. 5 per hour.
- **Delete my account** (customers only): `GET /customers/me/deletion` shows what will happen; `POST /customers/me/delete` with `{"confirm": "DELETE"}` (typed by the person).
  - At once: logged out everywhere; open bookings cancelled (`CANCELLED_BY_CUSTOMER`, points back into the wallet, stock released; already past 24h → forfeited as usual); waiting discount requests declined; the person is hidden — not in shops' customer lists or leads, marketplace items not shown, reviews show no name, shops see bookings as "Deleted user" without a number. Wallet points are kept **frozen**.
  - **Within 120 days**: logging in with the same number brings everything back, points included (cancelled bookings stay cancelled).
  - **After 120 days** (daily job 02:50 UTC, or at the next login if earlier): name, number, address, location and consent, shop links/favourites, leads, marketplace items and photos, review texts, notifications and login rows are removed; frozen points are set to 0 with an `ACCOUNT_DELETED` ledger entry. Bookings, wallet entries and review stars stay as "Deleted user" so shop and money records add up. The same number then signs up as a new account.
- **Retailers** do not delete themselves: on the shop dashboard they send a deletion request (`POST /retailers/me/deletion-request`, cancel with `DELETE`; sets `retailers.deletion_requested_at`). The shop stays online until an admin acts. Admin sees the count on the Overview, an "Asked to delete" filter in Retailers (`?deletion_requested=true`) and a banner on the shop page; a SUPER_ADMIN contacts the owner and removes the shop (plan, payments, bookings).
- A privacy notice page (`/privacy`, public) in plain language, linked from the profile and the login/signup screen. It is marked as a summary: the final legal text comes from the owner/lawyer.
  - It also says (owner request 2026-12-07): (a) with contact consent, a joined shop may get the customer as a lead from product views, favourite and WhatsApp/Call taps in the last 30 days (§4.10), and turning consent off stops it at once; (b) **no data goes to any advertising company and the app has no Facebook, Google or other ad trackers.** Adding any tracker, analytics SDK or new data sharing needs this notice updated first.
- **Grievance Officer**: admin Settings → "Grievance Officer" (`grievance` setting: name, email, phone; SUPER_ADMIN only; email/phone checked). Public `GET /legal` gives it to the privacy page, which shows "to be announced" until name + email or phone are set. Production launch waits for the legal text and this contact.

### 4.15 About and Terms pages (owner decisions 2026-12-07)

- Public `/about` (what SHOWCASE is, how it works in 3 steps, for shop owners, company details) and `/terms` (plain-language summary marked "final legal terms by the lawyer before launch").
- Links **About · Terms · Privacy** at the bottom of every page except admin (home included).
- Terms state only real app rules: one account per number with OTP; points are a discount, not money (no cash-out, sale or transfer); bookings (24 h, "I bought it", forfeit, shop cancel returns points, 2/5/20 limits); the shop is the seller and is responsible for product, price, bill and warranty; marketplace deals are between buyer and seller; shop plans, trial and grace; misuse can stop an account; complaints to the Grievance Officer.
- **Shop plan fees are not refunded** (owner decision 2026-12-07): the plan runs to the end of the paid period.
- **Company details**: admin Settings → "Company details" (`company` setting: name, registered address, email, court city; SUPER_ADMIN only). Public via `GET /legal`; About shows "will be published before launch" and Terms omit the courts line until name + address are set. Production launch waits for them.

## 5. Subscription System (Admin-controlled)

- Plans: BASIC, PRO, PREMIUM. No free plan. Prices, features and limits are all editable by admin.
- **Admin settings** (store in `platform_settings` JSONB + per-retailer overrides):
  1. Free trial: enable/disable, duration in days/months, which plan the trial gives
  2. Increase/decrease base price of any plan (apply to new retailers only or all)
  3. Personalised offer for a specific retailer (percent discount / fixed discount / custom price, with validity dates and reason)
  4. Extend a specific retailer's grace period (default grace days is also a global setting)
- **Final price resolution order**: (1) subscription `price_override` → (2) active `retailer_offer` → (3) `plan.base_price` (monthly) / `plan.yearly_price` (yearly).
- **Owner decisions (2026-10-18):**
  - Billing cycles: **monthly or yearly — the retailer chooses**. Yearly default = "4 months free". Prices are **GST-inclusive** (18%, shown separately on the receipt).
  - Payment: **Razorpay** (keys added to `.env` when the account is ready). Until then, and for retailers who pay by UPI/cash, an admin records the payment manually ("Mark paid"). Every payment, either way, is recorded with its period.
  - Free trial default: **enabled, 30 days, PRO plan**; given once per retailer, started automatically when the SUPER_ADMIN switches the shop's **Go live** ON for the first time (§3).
  - Trial ending without payment → **GRACE** (default 7 days) → EXPIRED, same as a paid period.
  - **Plan change** (e.g. BASIC → PRO) by the retailer takes effect **from the next renewal** (the paid period starts when the current one ends). An admin can change the plan **immediately**.
  - Paying before the current period/trial ends adds the new period after it (no days lost).
  - Base-price change "new retailers only": existing subscriptions keep their current price as a recorded `price_override` (grandfathered) for the same plan and cycle.
  - Admin roles: SUPER_ADMIN (everything) and SUPPORT (view, extend grace, record payments — no price/offer/plan/settings changes).
  - **Admin reports (owner request 2026-12-06)**: an admin lands on `/admin` after login (unless a page asked for another). Overview = approval requests waiting, users (total / today / 7 / 30 days, from THE-MANAGER), shops (approved / pending / rejected, live per plan, trial, expired), plan income (this month, last month, total, online vs recorded by admin; GST-inclusive, by payment date in IST) and Community Marketplace counts. Users list + detail (shops joined, bookings, wallet, market items) and shop activity on the retailer page (products, customers, bookings by status, rating). Reports are **view only**. Phone numbers: SUPER_ADMIN sees full numbers and can search by number (each list/detail view is written to the audit log); SUPPORT sees masked numbers.
  - The lifecycle job runs **hourly** (more precise than daily); reminders 3 days before expiry are de-duplicated.
- **Lifecycle**: `TRIAL → ACTIVE → GRACE → EXPIRED` (also CANCELLED). When the period ends, status becomes GRACE and all features continue until `grace_ends_at`; when grace ends, status becomes EXPIRED. Celery daily job handles transitions and sends reminders 3 days before expiry (push + WhatsApp-ready notification).
- Audit log for every admin change (`subscription_audit_log`: admin, action, old/new value, timestamp).

### Status behaviour matrix

| Status | Shop publicly visible | Add/swap products | New bookings/orders | Complete existing bookings |
|---|---|---|---|---|
| TRIAL / ACTIVE / GRACE | Yes (within plan scope) | Yes (per plan rules) | Yes | Yes |
| EXPIRED | **NO** | No | No | **YES** |

- **Expired retailer exception**: public discovery hides the shop, BUT any customer who has an open RESERVED booking with that retailer still sees the shop in their "My Bookings/Favourites" with a limited view (address, contact, WhatsApp, booking). Expired retailers keep limited login access ONLY to complete existing bookings. No data is deleted; renewing restores everything.
- Expired-state details (owner decisions 2026-10-18):
  - Limited view = shop name, address, phone, WhatsApp, timings, map link and the customer's own open bookings — no product list. Shown only while the customer has an open RESERVED booking; it disappears when the booking closes (bought / forfeited / cancelled).
  - Favourites: an expired shop stays in the list, greyed, "currently unavailable", with no details (unless the limited view applies). It returns to normal when the plan is renewed.
  - Expired retailer can use: Dashboard (wallet balance and reward payouts visible), Plan (renew) and Bookings (see and cancel open bookings, history). Products, Share & QR and the Customers list are closed with a "renew your plan — all data is safe" message. Joining reward offers needs a live plan; an earlier joined offer still pays if qualified.

## 6. Database Tables (minimum)

users, retailers, customers, retailer_customers (favourites/source), products, product_swaps (swap history), bookings, wallets (+ wallet_ledger), wallet_redemptions, retailer_reward_offers (+ payouts), orders, shipments, reviews, shop_events, leads, plans, platform_settings, subscriptions, retailer_offers, subscription_payments, subscription_audit_log, notifications, admin_users.

Use UUID primary keys, created_at/updated_at on all tables, soft deletes where needed, proper indexes (GiST on location, composite on retailer_id+status, etc.), and Alembic migrations.

## 7. API Structure (FastAPI)

All endpoints are served under the `/api/v1` prefix.

```
app/
  api/        auth, retailers, products, bookings, wallet, orders, reviews,
              discovery, analytics, leads, subscriptions, admin
  models/     SQLAlchemy models
  schemas/    Pydantic schemas
  services/   booking_service, wallet_service, subscription_service,
              visibility_service, product_swap_service, courier_service, lead_scoring
  workers/    Celery tasks (booking_expiry, reminders, subscription_lifecycle)
  ml/         training, scoring
  core/       config, security, dependencies (require_plan, get_current_user, etc.)
```

- Implement a reusable dependency `require_plan(feature)` that checks subscription status and plan features, and `check_product_limit` / `check_weekly_lock` guards.
- Role-based access control (customer / retailer / admin).
- All business rules (booking points, wallet ledger, plan limits, visibility) must live in the service layer, with unit tests.

## 8. Non-functional Requirements

- Mobile-first, fast on low-end Android phones and 3G/4G; image compression and lazy loading; offline-friendly caching of browsed pages (PWA). A page never opened before shows a translated "You are offline" page instead of the browser error. Unknown shop links return HTTP 404; `/robots.txt` keeps account, admin and marketplace pages out of search engines; every shop page has a description for search results and link previews.
- UI language: **English by default** (owner decision 2026-10-18). The user can switch to Hindi (hi), Gujarati (gu), Marathi (mr), Telugu (te), Bengali/Bangla (bn), Kannada (kn) or Odia (or); the choice is remembered on the device and saved in the profile. Every language must have every UI string (enforced at build time); more languages (e.g. Tamil) can be added the same way.
- **UI conventions (owner decision 2026-10-18), apply to every current and future screen/dashboard:** headings, navigation links and tabs are shown in CAPITALS. This is one universal setting (`--heading-case` in `frontend/app/globals.css`); new screens must use h1–h4, the shared header/RetailerNav/AdminNav/`.tabs`, or the `ui-heading` class instead of styling headings themselves. Theme: navy blue + white with green accents.
- Security: OTP rate limiting, input validation, signed media URLs, no secrets in code, audit logs for money-related state changes.
  - QA pass (2026-12-05): the API answers only to its own host names (`ALLOWED_HOSTS`, required on staging/prod). A retailer's payment link must be `https://` to a public host name (no IP address, localhost or intranet name). Admin lists that can grow (flagged reviews, reward-offer participants) come one page at a time (at most 200). JSON answers over 1 KB are gzip-compressed, except login/refresh answers.
  - Audit 2026-12-06 (P5-01): general limit of 600 API calls per minute per visitor IP (`IP_REQUESTS_PER_MINUTE`, 429 + `Retry-After: 60`); `/health*` and private/Docker addresses (the web app's own page rendering) are not counted; if Redis is down requests are not blocked. Per-action limits (OTP, bookings, uploads, WhatsApp) still apply on top.
  - Audit 2026-12-06: the API sends no `server` header (uvicorn `--no-server-header`); the web app sends no `x-powered-by`.
  - Audit 2026-12-06 (DPDP): login rows (`refresh_tokens`: device name, times) are deleted by a daily job (03:50 UTC) one day after the refresh token expired; revoked but unexpired rows stay for reuse detection.
  - Audit 2026-12-06 (DPDP): API access logs keep the path and the names of query parameters but never their values (no GPS, phone numbers or search words in logs).
  - Admin screens: SUPPORT sees every admin page, but the SUPER_ADMIN-only controls (prices, plans, offers, settings) are shown view-only.
- Money in paise (integers), all timestamps in UTC, display in IST.
- Dockerized setup (docker-compose: api, postgres+postgis, redis, celery worker/beat), env-based config, OpenAPI docs.
  - Database logins (audit P6-03): migrations run as the owner (`POSTGRES_USER`, `MIGRATION_DATABASE_URL`); the API, worker and jobs run as `APP_DB_USER` (`backend/scripts/grant_app_role.py`, re-run on every start): no superuser, no CREATE/DROP/ALTER, no role creation, read-only `alembic_version`, and no UPDATE/DELETE/TRUNCATE on `wallet_ledger`, `reward_payouts`, `subscription_audit_log`, `product_swaps`.
  - Backups (audit P12-01): the `backup` compose service (`ops/backup.sh`) dumps the database daily (pg_dump custom format), checks each dump with `pg_restore --list`, keeps 14 days (`BACKUP_KEEP_DAYS`) in `BACKUP_HOST_DIR` (default `./backups`, git-ignored) and writes `LAST_OK`. Off-site copy: point `BACKUP_HOST_DIR` at a cloud-synced folder or copy it off the server daily. Restore and monthly drill: `docs/BACKUP_RESTORE.md`.
  - Dependencies (audit P11-02): Python 3.13 everywhere (Docker image = tests); `backend/requirements.lock` / `requirements-dev.lock` pin exact versions with hashes and every install uses `--require-hashes`.
  - Health (audit P12-02): `GET /health` = process alive; `GET /health/ready` = Postgres and Redis both answer (200, else 503 with only `ok`/`down` per part). Every compose service has `restart: unless-stopped`; the API container's healthcheck uses `/health/ready`, and the API starts only after Postgres and Redis are healthy. Plain Docker marks an unhealthy container but does not restart it. `GET /health/full` adds background jobs (heartbeat job every 5 min, `stale` after 15 min) and the daily backup (`LAST_OK` under 26 h, `BACKUP_DIR` mounted read-only; `off` when not mounted); an outside uptime monitor checks it every 5 minutes and alerts by SMS/email (`docs/MONITORING.md`).

- Brand (owner request 2026-12-06): the app name is written **SHOWCASE** in capitals everywhere, in every language. The home page shows the logo centred in its first card, and retailer and admin dashboard pages carry it as a faint watermark (files in `public/logos/`: `gadgets` (default) and `fashion`, served as WebP ~54 KB; the PNG originals stay for old cached links — audit P10-01; the home page keeps the logo's space and the buttons' space from the first paint so nothing jumps). A SUPER_ADMIN picks the logo in admin Settings (setting `brand`, audited); the app reads it from the public `GET /api/v1/brand`.

## 9. Build Order

1. Project scaffold, DB models and migrations (with PostGIS), auth (OTP+JWT)
2. Retailer profile, products with plan limits and weekly slot-swap lock
3. Customer signup via retailer link/QR + favourites
4. Discovery with PostGIS and plan-based visibility
5. Subscription system + admin controls (trial, pricing, offers, grace) + lifecycle jobs
6. Wallets (THE-MANAGER code redemption, points ledger) + booking with points + purchase + retailer reward offers — built as 6a (wallets + code redemption), 6b (bookings), 6c (reward offers)
7. Expired-retailer limited access behaviour
8. Ratings, analytics events and dashboard
9. Community Marketplace for used items between people (§4.13) — 9a listings/search/profile and 9b WhatsApp contact done; 9c safety (reports, admin queue, prohibited items) next (owner decision 2026-12-05)
10. Courier integration (abstract service + one provider) — **on hold (owner decision 2026-10-18)**; online orders/delivery are not built until the owner restarts this step
11. Lead scoring (rule-based first, then ML) — stage 1 rules done (owner decisions 2026-12-05); stage 2 ML after enough real data
12. PWA polish, i18n, push notifications

## 10. Instructions to the AI Assistant

Start with step 1 and 2. First show me the complete database schema (SQL/SQLAlchemy models) and the project folder structure for review, then proceed step by step. Ask me before making any assumption that changes a business rule above.

## 11. Testing Requirements (mandatory)

Write automated tests (pytest) for all business rules in the service layer. Do not mark a step complete until these pass. Test boundaries exactly, and use a controllable clock (freezegun or an injectable `now()`) instead of real time.

**Wallet and booking with points**
- Product without a discount, or with discount > price, is rejected
- Reservation rejected when wallet balance < discount (one paisa short → rejected; exactly equal → allowed)
- Purchase with balance < discount → full price, zero points deducted; balance ≥ discount → exactly the discount deducted
- Reservation deducts exactly the discount; points are never returned (no cancel refund)
- PURCHASED booking: no second deduction; points credited to the retailer's wallet exactly once
- FORFEITED booking: points go to nobody, record stays visible
- Reservation forfeited at exactly 24h 00m, not at 23h 59m; forfeit job runs once only (idempotent); stock is released
- Retailer cancellation returns the points to the customer exactly once; reservation without stock is rejected
- Wallet balance always equals the sum of its ledger entries and never goes negative; ledger is immutable
- Code redemption: same `request_id` reused on retry, a code is credited at most once, 404/409 credit nothing
- Reward offer: only opted-in retailers with ≥ threshold points in the period qualify; non-qualifiers keep their balance; payout = % of balance; their wallets reset to 0 via ledger
- Reward offer: exact threshold qualifies, one point less does not; points before the start / after the end don't count; payout recorded once per retailer; deduction = balance at the end (later points kept); overlapping offers rejected; no joining after the end or without a live plan

**Subscription and plans**
- Price resolution order: `price_override` → active `retailer_offer` → `plan.base_price`
- Trial → Active → Grace → Expired transitions happen on the correct dates; admin-extended grace period is respected
- Admin changes (trial, price, offer, grace) are written to `subscription_audit_log`
- No free plan exists; a retailer without an active plan cannot publish

**Plan limits and weekly swap**
- BASIC: 6th active product is rejected; PRO: 21st is rejected; PREMIUM: unlimited
- After a swap, add/remove/replace is rejected for 7 days; price/stock/photo edits are still allowed
- Swap is allowed again exactly after the lock ends; PREMIUM has no lock

**Visibility**
- PINCODE-scope shop is not shown to a customer in a different pincode; CITY-scope not shown outside the city; INDIA-scope shown anywhere within the customer's radius
- EXPIRED retailer is absent from public discovery, but IS shown (limited view) to a customer with an open booking with them
- Expired retailer can complete existing bookings but cannot add products or take new bookings
- Limited view only for a customer with an open booking, and gone once it closes; expired retailer's customer list / QR / product changes are refused, bookings list and cancel work
- Ranking is by distance ring (radius / 6), then rating; plan priority only as tie-break
- Radius boundary is exact (just inside shown, just outside hidden); without GPS the fallback uses profile pincode/city and rating order

**Product search**
- PREMIUM product found from another city and beyond the radius; PRO product only in the same city and within radius; BASIC product never in product search
- Expired retailer's products absent; hidden/deleted products absent; downgrade limit respected
- Spelling-tolerant match works; ranking is text match, then distance ring, then rating, then plan

**Security and data**
- A customer cannot read another customer's bookings or wallet; a retailer cannot access another retailer's data
- Feature gating (`require_plan`) returns 403 for features outside the plan
- No secrets in the repo; `.env.example` is provided

**UI / PWA (screenshots)**
- Take screenshots at mobile width (about 360px) for: retailer page, product list, booking flow, wallet screen, discovery list. Check layout, Hindi text rendering, and that PWA install works. Screenshots do NOT replace the backend tests above.

## 12. Git and Security Rules

- Private repo. Add `.gitignore` in the very first commit (`.env`, `__pycache__/`, `venv/`, `node_modules/`, `.next/`, uploads).
- Never commit secrets (Razorpay keys, JWT secret, DB password, courier/S3 keys). Use `.env` and commit only `.env.example`.
- CI (audit P11-03): `.github/workflows/ci.yml` runs on every push and pull request: backend pytest on PostGIS 16 with the hash-pinned lockfile, frontend typecheck + lint + production build + `npm audit --omit=dev`, and a gitleaks secret scan of the whole history. A red CI blocks merging.
- One build step = one branch = one PR (e.g., `step-2-products-and-weekly-swap`). Exception: when the Claude Code session is restricted to one branch, each step goes there as separate commits. Use clear commit messages (`feat: ...`, `fix: ...`).
- After each step, append a 5-line summary to `CHANGELOG.md`.
- **Test server (`ENV=staging`, owner decision 2026-12-05)**: for testers before launch, services that are not connected yet are mocked.
  - OTP: no SMS is sent. Only the numbers in `TEST_PHONES` can log in, with the fixed `TEST_OTP_CODE`. Every other number is refused (`not_test_number`). The normal OTP limits (5 wrong tries, single use, rate limits) still apply.
  - THE-MANAGER: the mock server runs next to the app. Razorpay: the free Test Mode keys (no real money).
  - Every page shows a "TEST MODE" strip. Staging keeps the production rules for secrets, database password and CORS.
  - Production (`ENV=prod`) refuses the test login settings and the mock THE-MANAGER key.
- **Local test accounts (owner request 2026-12-06)**: `python -m scripts.seed_roles` (dev/staging only) creates the demo shops and one account per role: SUPER_ADMIN, SUPPORT, customers with and without points/consent, retailers (BASIC/PRO/PREMIUM), a retailer with no shop yet, a user to try "Make retailer" on, plus spare numbers for new signups; it prints the list and the `TEST_PHONES` value. With `SMS_PROVIDER=test` and `TEST_OTP_CODE` in `.env`, these numbers log in with the fixed code on a local `ENV=dev` too.

## 13. Working Rules for Claude Code (read every session)

- Read `SPEC.md` at the start of every session. It is the single source of truth for this project.
- To change any business rule: update `SPEC.md` first, then update code and tests. Keep all three in ONE commit. Use a commit message like `spec: change cancel window to 12h`.
- If code and `SPEC.md` disagree, ask me. Do not silently change either one.
- One build step = one branch = one PR. Branch name: `step-N-short-name`.
- Do ONLY the step I ask for. Do not build later steps on your own.
- Before writing code for a step, show me the plan/schema and wait for my approval.
- Write unit tests for all money, wallet, booking, subscription, visibility and plan-limit logic (see Section 11). Run them before every commit.
- Never commit `.env` or any secret. Only `.env.example` goes in the repo.
- After each step, add a 5-line summary to `CHANGELOG.md`.
- If you must make an assumption about a business rule, ask me first.
- Keep this file and `CLAUDE.md` in the repo root. `CLAUDE.md` only needs one line: "Read SPEC.md first, and follow Section 13."
