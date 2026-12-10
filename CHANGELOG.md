# Changelog

## Step 1 — Scaffold, DB schema, OTP + JWT auth
- FastAPI backend scaffold (`backend/app`: core, db, models, schemas, services, api/v1, workers, ml), docker-compose (api, postgis, redis, celery worker/beat), `.env.example`.
- All 24 SPEC §6 tables as SQLAlchemy models + Alembic `0001` migration (PostGIS, GiST on `retailers.location`, money in paise, UUID PKs, timestamps).
- `credit_ledger`, `subscription_audit_log`, `product_swaps` are append-only at DB level (trigger blocks UPDATE/DELETE); plans seeded at ₹199/₹399/₹999.
- Phone OTP login (hashed codes in Redis, per-phone/per-IP rate limits, 5-attempt lockout) + JWT access/refresh with rotation and reuse detection.
- 34 pytest tests (OTP, tokens, RBAC basics, migration guarantees) against real Postgres+PostGIS with an injectable clock.

## Step 2 — Retailer profile, products, plan limits, weekly slot-swap
- Retailer shop: create (one per phone), view/edit profile, public storefront `/api/v1/retailers/{slug}` (only with TRIAL/ACTIVE/GRACE subscription), share link, WhatsApp `wa.me` link, downloadable QR PNG.
- Products: add / edit / hide / atomic multi-slot swap; plan limits BASIC 5, PRO 20, PREMIUM unlimited, enforced under a row lock so parallel requests cannot exceed the limit.
- Weekly lock: first-time listing is free; afterwards every add/remove/replace is a swap that locks for 7 days (PREMIUM never locks); price/MRP/stock/photos/description editable during lock; swap history recorded.
- Downgrade handling: public page shows the most recent N products until the retailer picks which to keep (`/products/keep`, not a swap); `require_plan(feature)` dependency returns 403.
- 36 new tests (70 total): every SPEC §11 plan-limit / weekly-swap boundary, RBAC between retailers, expired shops, concurrency.

## Spec change — bookings move to wallet points (owner decision)
- SPEC §4.4/§4.5 rewritten: no real-money advance, 8-hour refund or store credit; reservations deduct the product's wallet discount in points, never refunded; PURCHASED → points go to the retailer's wallet, FORFEITED → points vanish (record kept).
- Every product now has a mandatory `wallet_discount_paise` (0 < discount ≤ price), editable even during the weekly lock; enforced in schema, service and a DB check constraint.
- Migration `0002`: adds the discount column, drops `retailers.advance_*`, `bookings`, `customer_credits`, `credit_ledger`, `payment_confirmations` (bookings are recreated for points in step 6).
- Customer with fewer points than the discount buys at full price (no partial use); admin retailer reward offers (threshold → % cash, then wallet reset) added to SPEC.
- Wallet + THE-MANAGER code redemption moved to step 6; 72 tests passing.

## Step 3 — Customer signup via retailer link/QR + favourites
- API: `POST /retailers/{slug}/join` (idempotent, keeps first source LINK/QR), customer profile + DPDP consent (`/customers/me`), favourites add/list/remove, retailer's paginated customer list (`/retailers/me/customers`).
- Rules: only live shops can be joined, no joining your own shop, unfavourite keeps the customer in the retailer's list, phone shown to retailer only with consent (masked otherwise), consent unticked by default and withdrawable.
- Frontend started: Next.js 16 PWA (manifest, service worker, icons), Hindi + English, screens for shop page, OTP login, profile/consent, favourites; join flow login → profile → join → favourites.
- E2E run in Chromium at 360px: full QR join flow, no horizontal scroll, Hindi rendering OK, service worker registered; screenshots in `docs/screenshots/step-3/`.
- 14 new backend tests (86 total) + dev demo seed script; frontend typecheck and production build clean, `npm audit` 0 vulnerabilities.

## Step 4 — Discovery with PostGIS and plan-based visibility
- `GET /api/v1/discovery/shops`: live subscriptions only; PINCODE/CITY/INDIA scope from the plan; `ST_DWithin` radius filter + `ST_Distance` on the GiST-indexed geography column; works logged-out (GPS + optional pincode/city) and logged-in (profile pincode/city/radius always win).
- Ranking (owner decision): radius split into 6 rings → ring, rating, plan priority, exact distance. No-GPS fallback: profile pincode/city, ordered by rating then plan.
- Customer profile gets a saved search radius (2/5/10/25/50 km, default 5); category filter; favourite flag per result.
- Frontend: "आस-पास की दुकानें" screen (GPS with fallback, radius chips, category filter, favourite heart, load more); radius in profile; logout moved to profile; home/PWA start on discovery.
- 24 new tests (110 total) incl. exact radius boundary (4990 m in / 5010 m out), every scope, expired/no-plan hidden, ring ranking; browser e2e at 360px with and without GPS; screenshots in `docs/screenshots/step-4/`.

## Step 4b — Product search (PREMIUM all India, PRO in city)
- `GET /api/v1/discovery/products?q=`: PREMIUM products from all over India (no radius), PRO products only in the customer's city and radius, BASIC never (owner decision; SPEC §4.8a).
- Spelling-tolerant Hindi/English search with `pg_trgm` (migration `0003`: trigram index on product name + category index); downgrade limit and live-subscription rules respected.
- Ranking: word match → contains → fuzzy, then distance ring (far PREMIUM shops after nearer ones), then rating, then plan.
- Two-phase query (index-only id lookup, then ranking on that set) after profiling: ~9 ms per search on 50k products / 200 shops; very generic words (matching every product) ~0.5 s — candidate cap 2,000.
- Frontend: "दुकानें | प्रोडक्ट्स" tabs on the discovery screen; 18 new tests (128 total); e2e screenshot `docs/screenshots/step-4/4-product-search-hi.png`.

## Retailer screens (before step 5)
- Retailer signup: create shop (name, auto shop-link, category, address, pincode/city, WhatsApp, UPI, payment link, GPS shop location).
- Dashboard: plan + status, active products vs plan limit, customer count, lock status banner (first listing free / 7-day lock / locked until … / no lock on PREMIUM), "no plan" warning.
- Products: add (rupees → paise, discount ≤ price checked), edit (name locked during the weekly lock), hide, multi-slot swap with lock confirmation; hidden products listed.
- Share & QR (copy link, WhatsApp share, QR download) and customer list (phone only with consent). Header shows "मेरी दुकान" for retailers.
- API: `/retailers/me` now also returns `swap_locks`, `first_listing_free`, `active_products`, `max_products`, `customers_count`. Browser e2e of the whole retailer journey at 360px; screenshots in `docs/screenshots/retailer/`.

## Languages — English default + 7 Indian languages
- UI is English by default (owner decision; SPEC §8). Users can switch to Hindi, Bangla, Telugu, Marathi, Gujarati, Kannada or Odia from a dropdown in the header (each shown in its own script); the choice is remembered on the device and saved in the profile.
- Strings moved to `frontend/lib/locales/<code>.ts`; every locale is typed against English, so a missing translation fails the build (verified).
- Dates use the matching Indian locale (e.g. `gu-IN`); backend accepts `en|hi|gu|mr|te|bn|kn|or` as `preferred_language`; WhatsApp share text now English.
- Checked in Chromium at 360px for all 8 languages, logged out and as a retailer (longest header): no overflow, nav links on one line; screenshots in `docs/screenshots/languages/`.
- Translations were written by the AI assistant — a native-speaker review is recommended before launch.

## Step 5 — Subscriptions, payments and admin controls
- Plans monthly or yearly (retailer's choice; yearly "4 months free": ₹1,599 / ₹3,199 / ₹7,999), GST-inclusive with GST shown; price order override → offer → base; free trial (default 30 days PRO) auto-starts with the shop, once per retailer.
- Subscription status is derived from paid periods: TRIAL/ACTIVE → GRACE (default 7 days, per-retailer extension) → EXPIRED; paying early queues the next period (no days lost), so retailer plan changes apply from the next renewal; admins can change a plan immediately. Hourly Celery job + de-duplicated 3-day reminders.
- Razorpay Orders + Checkout with payment-signature and webhook verification (idempotent, amount-checked) — switches on when keys are set; admins can record UPI/cash payments meanwhile.
- Admin (SUPPORT / SUPER_ADMIN): retailer list/search, record payment, extend grace, price override, offers, immediate plan change, plan prices (new-only grandfathering or all), plan features, trial/grace/GST settings; every change in the append-only audit log. Admin screens at `/admin` (English), retailer "Plan" screen in all 8 languages.
- Migration `0004`; `scripts/create_admin.py`; 42 new tests (171 total); browser e2e: trial → admin offer + payment → retailer sees offer price and queued yearly period; screenshots in `docs/screenshots/step-5/`.

## UI convention — capital headings everywhere
- One universal setting (`--heading-case` in `frontend/app/globals.css`) puts every heading (h1–h4), header link, dashboard tab (`.rnav`) and toggle tab (`.tabs`) in CAPITALS; new screens get it automatically, custom headings use `ui-heading`. Recorded in SPEC §8 as a rule for all future screens. Indic scripts are unaffected (no capitals).

## Sessions & logout
- Logout now ends the session on the server too, effective immediately: access tokens carry a session id (`sid`) that is checked on every request.
- Profile → "Logged-in devices" (browser + phone type, last active, "this device"), log out any one device or all other devices (lost phone).
- Customers/retailers: logged out after 30 days without use (sliding); admins: logged out 12 h after login even if active (`ADMIN_SESSION_HOURS`). A device whose session ended is sent to login with "You were logged out" (all 8 languages).
- Migration `0005`; 10 new tests (181 total); two-device browser e2e; screenshots in `docs/screenshots/sessions/`.

## Step 6a — Wallets and THE-MANAGER code redemption
- Customer and retailer wallets (1 point = 1 paisa) with an append-only `wallet_ledger` (DB trigger) and a cached balance that can never go negative (service check + DB constraint); balance always equals the ledger sum.
- Code redemption per the agreed contract: the attempt is saved before calling THE-MANAGER; lost responses are retried with the same `request_id` (3 immediate tries + a 5-minute Celery job); 404/409 rejected, 401/503 reported as integration errors; a code can be credited at most once in Showcase; the raw code is not kept; 10 attempts/hour per customer.
- `scripts/mock_the_manager.py` (dev stand-in with demo codes) and the real HTTP client tested against it, incl. replay and float rejection.
- Screens: customer Wallet (balance, add code, history) in all 8 languages; wallet points tile on the retailer dashboard. Migration `0006`; 17 new tests (198 total).

## Step 6b — Bookings with points + shop discount on unlisted items
- Customer reserves a product with wallet points (the product's wallet discount is held, 1 unit of stock is held); multiple bookings allowed, including the same product.
- Only the customer can complete a booking by tapping "I bought it" — the retailer cannot; points then go to the retailer's wallet once (double tap is harmless), even if the shop's plan has expired since.
- 24 hours (exact boundary) without "I bought it" → FORFEITED: points are gone, stock is released, record kept; Celery job every 5 minutes (idempotent).
- Retailer can cancel an open booking with a reason (e.g. out of stock): points return to the customer once and stock is released.
- SPEC §4.4a: retailer can send a wallet discount for an item that is not listed online (customer's phone + amount + item); points move only after the customer confirms in the app within 30 minutes; decline/expiry moves nothing; the retailer never sees the customer's balance.
- Migration `0007` (bookings, shop_discount_requests, two new ledger types); new pages `/bookings` (booking number, countdown, "I bought it", discount requests) and retailer `Bookings` tab; text in all 8 languages.
- 22 new backend tests (220 total); 360px browser run of the full flow with screenshots in `docs/screenshots/step6b/`.

## Step 6c — Retailer reward offers
- SPEC §4.5 owner decisions recorded: one offer at a time (DB exclusion constraint blocks overlapping periods), points received in the whole period count (booking purchases + discounts on unlisted items), joining needs a live plan, payout = floor(balance at the end × percent), only those end-balance points are removed (later points stay).
- Admin `Rewards` page: create (SUPER_ADMIN), cancel before any payout, participants with collected points / qualifies / payout, record the cash payout with date and reference (SUPER_ADMIN or SUPPORT); payout records are append-only; payouts per retailer must go in offer order (no double cash on the same points).
- Retailer dashboard card: offer terms, join/leave, progress bar, "target reached", payout history; texts in all 8 languages.
- Wallet ledger entries now carry the app clock time, so periods are judged consistently (and testable).
- Migration `0008`; 13 new backend tests (233 total); 360px browser run (admin → retailer → customer purchase → payout) with screenshots in `docs/screenshots/step6c/`.

## Step 7 — Expired-retailer limited access
- SPEC §5 owner decisions recorded: what the limited view shows and for how long, greyed favourites, which retailer screens stay open.
- Customer with an open booking at an expired shop gets a limited view (`/bookings/shop/{slug}`): address, WhatsApp, call, map link, timings and their open bookings — no products; it closes as soon as the booking is bought / forfeited / cancelled. Everyone else still gets "shop not available".
- Favourites keep expired shops, greyed as "Currently unavailable" with no details, or "You have an open booking here" linking to the limited view; renewal brings them back to normal.
- Expired retailer: dashboard says "plan ended — renew, nothing is lost", shows Renew + Bookings, wallet and reward payouts; Products / Share & QR / Customers show a "renew to open this" screen and their APIs return `subscription_required`; bookings list and cancel keep working.
- 3 new + 1 updated backend tests (236 total); 360px browser run with screenshots in `docs/screenshots/step7/`.

## THE-MANAGER resident signup prefill (Showcase side)
- SPEC §4.12 build decisions recorded; the integration doc now says the Showcase side is built.
- `/welcome?prefill=<token>`: the token is removed from the address bar at once and never sent twice; the page has `Referrer-Policy: no-referrer`. The backend redeems it once with THE-MANAGER (same `request_id` on retry), keeps the data 15 minutes in Redis and gives the browser only the mobile number.
- Login opens with that number filled in (editable); after OTP the profile form is filled — only for the same verified number, read once, only empty fields, consent unticked; nothing is stored until Save; email is never stored. Then the resident lands on nearby shops.
- Any problem (unknown / expired / used token, wrong key, THE-MANAGER down, rate limit 20/hour/IP) falls back to the normal signup with a friendly message. A resident can always sign up directly; the account is the mobile number.
- Customers get optional society / address / flat / floor / state and `signup_source` (DIRECT | THE_MANAGER) — migration `0009`.
- Mock THE-MANAGER gained `/dev/shop-now` and the redeem API; 8 new backend tests (244 total); 360px browser run with screenshots in `docs/screenshots/prefill/`.

## Step 8a — Ratings and reviews
- SPEC §4.7 owner decisions recorded (and §4.9 analytics decisions for step 8b).
- Customer rates a purchase — a booking marked "I bought it" or a confirmed discount on an unlisted item — with 1–5 stars and an optional comment, once per purchase, within 30 days, and can change it within those 30 days ("Rate your purchases" on My bookings). Not on your own shop.
- Shop page shows the average, count and latest reviews; names appear as "Ravi V.", never the phone number. `rating_avg` / `rating_count` (used by discovery ranking) count only visible reviews.
- Retailer `Reviews` tab: all reviews, "Report abusive review" with a reason. Admin `Reviews` page: flagged queue, Hide (out of the page and the average) or Keep; any admin role may moderate.
- Migration `0010`; 4 new backend tests (248 total); 360px browser run with screenshots in `docs/screenshots/step8a/`.

## Step 8b — Shop analytics (Insights)
- Shop page sends shop_view (once per browser per 30 min), product_view (when half a product card is on screen), WhatsApp and call clicks; favourite_add, booking_start and booking_confirmed are recorded by the backend itself. Visitor = logged-in customer or a random per-browser id; the retailer's own visits are ignored; no location is stored; per-visitor rate limit; only live shops are tracked.
- Retailer `Insights` tab (PRO / PREMIUM): 7 / 30 / 90 days — visitors, shop views, WhatsApp and call clicks, favourites, booking conversion, a visitors-per-day bar chart with hover/tap details and a table view, new vs returning visitors, bookings, most seen products. BASIC sees "X people viewed your shop in the last 7 days" with an upgrade note; an expired plan shows the renew screen.
- Raw events older than 13 months are deleted by a daily job.
- 4 new backend tests (252 total); 360px browser run (real visitor events + 30 days of sample data in the dev database only) with screenshots in `docs/screenshots/step8b/`.

## Security audit (2026-10-18)
- Full review in four areas (login/sessions, money/points, data exposure, frontend/config/dependencies); 18 findings fixed with regression tests (race tests use real threads and fail on the old code). Details, open items and the production checklist: `docs/SECURITY.md`.
- Highlights: OTPs no longer logged outside dev and production refuses unsafe settings; Postgres/Redis local-only with a Redis password; atomic OTP verification; no name-fishing via shop discount requests; payment/payout race fixes; open redirect closed; CSP and security headers; input limits.
- Frontend now has ESLint (`npm run lint`, 0 errors). Backend: 273 tests passing.

## Step 9 on hold
- Owner decision: courier integration (online orders and delivery) stays pending; SPEC §9 build order marked accordingly.

## Deep audit (2026-10-19)
- Five read-only reviews (SPEC conformance, logic, frontend, a second security pass, performance); fixes in three commits.
- Security pass 2: open-redirect bypass via dot segments, chunked uploads past the body limit, non-ASCII digits in phone numbers, case/space/zero-width tricks in manual payment references (now unique), admins acting on their own shop, `ENV` typos. Price overrides are bound to their plan + billing cycle (migration `0011`).
- Logic: months counted in Indian time and back-to-back periods without lost days; lifecycle job locks one subscription at a time; races in discount-request expiry and THE-MANAGER retries; downgraded shops show and book the same products everywhere.
- Frontend:
  - Booking checks the discount the customer saw, so a stale page cannot charge more points (`discount_changed`). The shop page refreshes prices on open.
  - Several tabs refreshing their login at once no longer log each other out.
  - Errors from the server appear in the person's language. Every page shows "Could not load — Try again" instead of loading forever. Polling pauses in hidden tabs.
  - /discover no longer waits for an unanswered location prompt.
  - Unknown product ids say "Not found". Login returns to the page you were on, and the language saved in the profile follows you across devices.
  - Units, star labels and plan status are translated, digits are 0–9 everywhere, green text meets WCAG AA contrast, tap targets are larger and repeat taps are guarded.
- Demo seed works with the unique payment reference. Backend: 294 tests passing.

## Spec change — Community Marketplace (owner decision 2026-12-05)
- SPEC §4.13 added: people sell their own used items from personal accounts (retailers too, never from the shop), at most 5 active listings each, free.
- Public profiles without phone number or home address. In-app chat, with "Share my number" and "Request number" (accept/decline). Only the two people in a deal see their chat and numbers. Block and report, a prohibited-items list, and rate limits.
- Build order: the marketplace becomes step 9; courier moves to step 10 and stays on hold. README gets a short "planned" section. No code yet.

## Test server mode (staging)
- `ENV=staging` for testers before launch (owner decision; SPEC §12).
  - No SMS: only the owner's `TEST_PHONES` can log in, with a fixed `TEST_OTP_CODE`. Other numbers are refused. OTP limits still apply.
  - Mock THE-MANAGER runs alongside (`docker-compose.staging.yml`). Razorpay runs in test mode.
  - A "TEST MODE" strip shows on every page (translated into all 8 languages).
- Staging keeps the production rules for secrets, database password and CORS. Production refuses the test login settings.
- 10 new backend tests (304 total). `.env.example`, README and `docs/SECURITY.md` are updated.

## Step 9a — Community Marketplace: listings, search, public profile (2026-12-05)
- Personal-account marketplace for used items (SPEC §4.13): sell, edit, renew (+30 days), mark sold, remove. At most 5 live listings per account, checked under a row lock (a race test proves it). Expiry is derived from `expires_at`, so no job is needed and expired items vanish at the exact second.
- Location permission is required to post; the point is stored rounded to ~100 m and never returned. Buyers choose 2/5/10/20/30 km (30 km maximum, enforced by the API) and see whole-km distances only ("< 1 km", "~3 km"). Without location, items in the profile city are shown.
- Fixed categories (incl. Bicycles and Cars & bikes), ₹0 shown as "Free", conditions Like new / Good / Fair, search by title, price range, "my society only", sort newest / nearest / price.
- Photos 1–5 per listing: the phone shrinks them (≤ 900 KB), the server accepts only JPEG/PNG/WebP, re-encodes as JPEG ≤ 1600 px without EXIF/GPS, stores them in Postgres, serves only attached ones, and a daily job deletes uploads never used within a day. 30 uploads/hour per user.
- Public profile: name, optional photo, city, member since, items sold, live listings. Phone, address, flat, floor and email are never in any marketplace response (tested). A name is required before selling.
- Frontend: `/market`, `/market/new`, `/market/[id]`, `/market/[id]/edit`, `/market/mine`, `/market/u/[id]`; entry card at the bottom of Nearby and Profile; all 8 languages. Checked at 360 px with two users (seller and a buyer 3 km away).
- Migration `0012`; `pillow` is now an explicit dependency; "market" is a reserved shop link. 22 new backend tests (326 total).

## QA fixes, part 1 — accessibility, forms, admin, API hardening (2026-12-05)
- Marketplace "Add photo" and profile "Change photo" are real buttons, so keyboard and screen-reader users can post. Product stock that isn't a whole number now shows an error (all 8 languages) instead of saving 0.
- Labels on the share link and the admin dropdowns and inputs. Header links and checkboxes are at least 24 px tall. SUPPORT keeps every admin page but sees prices, plans, offers and settings as view-only (`GET /admin/me` gives the role).
- Flagged reviews (50 per page, at most 200) and reward-offer participants (100 per page, "Show more") are paged instead of loading everything.
- Payment link: https and a public host name only. The API answers only to `ALLOWED_HOSTS` (+ localhost/api) and gzips JSON over 1 KB except login answers. Security headers are now plain ASGI middleware.
- 7 new backend tests (333 total). `.env.example` and `docs/SECURITY.md` list `ALLOWED_HOSTS`.

## QA fixes, part 2 — offline page, 404s, SEO, PWA (2026-12-05)
- A page never opened before now shows a translated "You are offline" page (8 languages) instead of the browser error. The service worker cache moves to `showcase-v3`, and the update still replaces the old cache.
- Unknown shop links return a real HTTP 404. `/robots.txt` keeps account, admin and marketplace pages out of search engines. Every shop page has a meta description (a fallback when the shop wrote none). Lighthouse SEO is 100 on public pages.
- /discover: no request without a location when logged out (no console 400), and the list no longer jumps when the location arrives (mobile layout shift 0.107 → 0.058). Shop pages count product views only from fresh data, so a product removed in the last minute no longer causes a 400.
- Manifest: `id`, separate `any` and `maskable` icons (new padded maskable icons), phone and desktop screenshots. Preconnect to the API origin.
- Re-tested locally: API 99/99, UI 82/82, PWA 60/61 (the SW update check passes through the proxy), security 73/74 (CSP on API JSON is info only), load test zero 5xx, axe clean.

## Step 9b — Marketplace "Chat on WhatsApp" (replaces the in-app chat)
- Owner decision: no in-app chat. The in-app chat, number sharing and block from commit 78b6643 are removed (never deployed; its migration is replaced by a new `0013`).
- Listing page: "Chat on WhatsApp" button right below the photos; opens `wa.me` to the seller's login number with a ready message in the buyer's language. Not shown on your own, sold, expired or removed listings.
- Seller choice per listing, "Show a Chat on WhatsApp button" (default on), in the listing form; migration `0013` adds `market_listings.show_whatsapp`.
- The number is never in listing/search/profile data: `POST /market/listings/{id}/whatsapp` gives it only on a tap, 30 a day per person; marketplace card text no longer says the number stays private; 5 new strings in 8 languages.
- 5 new tests (338 total); also reserved the slugs `screenshots`, `robots`, `sitemap`, `not-found` (fixes a failing route test from the QA PWA/SEO fixes).

## Step 9b+ — Marketplace listing details (owner decision)
- Required: title, price, 1–5 photos, condition (the form now makes the seller pick a condition). Everything else optional, including category ("Other" when not chosen).
- New optional fields: brand, model, year bought (last 30 years), bill?, warranty?, fixed/negotiable price; category extras — mobiles storage/RAM, cars & bikes km/fuel/owner, furniture material, fashion size.
- Server checks every extra against its category (wrong field or value refused, never cut); a category change clears old extras; migration `0014` adds the columns, a JSONB `details` and DB checks.
- Listing page: "Details" box with only the filled fields, "Negotiable"/"Fixed price" next to the price; search matches brand and model; location unchanged (area + approx. distance).
- 20 new tests (358 total); 33 new strings in 8 languages; browser-checked at 360 px (form, buyer view, edit).

## Step 11 (stage 1) — Rule-based lead scoring (owner decisions 2026-12-05)
- Score over the last 30 days: product view ×1, favourite ×3, WhatsApp/call tap ×5, each extra IST visit day ×2; a customer at 10 or more is a lead for that shop. PRO and PREMIUM only (migration `0015` turns `ml_leads` on for PRO).
- Only signed-in customers with "retailer may contact me" consent; their leads vanish at every shop the moment consent is withdrawn, and a shop's leads go when it loses the plan feature.
- New retailer "Leads" tab: name, phone, reason (top product, favourite, taps, visit days), WhatsApp/Call buttons, status New / Contacted / Bought / Hidden that refreshes never overwrite; BASIC sees an upgrade note.
- Refreshed when the retailer opens Leads and by a nightly 04:10 UTC job; `leads` gains `details` JSONB, `last_activity_at` and a (retailer, status) index.
- 7 new tests (365 total); 24 new strings in 8 languages; browser-checked at 360 px (PRO list, status changes, Hindi, BASIC lock, consent withdrawal).

## Step 9b++ — Marketplace: users only, one photo, items leave with their photo (owner decisions 2026-12-06)
- Only users without a Showcase shop can sell (`shop_owner_cannot_sell`); opening a shop deletes the user's unsold items and photos. Shop owners still browse and contact sellers; the app shows "Shop owners sell in their shop".
- One photo per item (required); still at most 5 active items. No renewal: after 30 days a nightly job (03:45 UTC) deletes the item with its photo, and the seller lists it again.
- Removing deletes the item and photo; marking sold deletes the photo and keeps a bare record for "items sold". Closed items are visible to nobody; "My listings" shows only active ones. SPEC §4.13 also states: no wallet points in the marketplace.
- Migration `0016` cleans existing data: shop owners' unsold items, extra photos (the cover stays), removed/expired items, and sold items' photos (checked on real data before/after).
- 6 new tests and 4 rewritten (371 total); 3 new and 4 changed strings in 8 languages; browser-checked at 360 px (one-photo form, sold flow, shop owner view in English/Hindi).

## Step A — Separate retailer accounts, shop-owner login, shop approval (owner decisions 2026-12-06)
- One phone can have two separate accounts, CUSTOMER and RETAILER, whose data never mix; shop owners log in at `/retailer/login` and see only their shop (own devices and logout on the dashboard); "own shop" checks compare phone numbers.
- New shops are PENDING until a SUPER_ADMIN approves them on the admin "Shop approvals" page (reject needs a reason, both audited); pending shops are not online, can fill details and add up to 5 products, and cannot buy a plan; the trial starts on approval.
- The owner sees pending / rejected-with-reason on the dashboard, edits details and resubmits; the marketplace's "shop owners cannot sell" rule is replaced by "customer accounts only".
- Migration `0017` moves every existing shop to a new retailer account with the same phone and marks it APPROVED (upgrade, downgrade and re-upgrade checked on QA data).
- 5 new tests and existing tests moved to shop accounts (374 total); 17 new strings in 8 languages; browser-checked at 360 px (signup, pending, reject, fix and resubmit, approve, same-phone customer account).

## Brand — SHOWCASE in capitals, dashboard logo watermark (owner request 2026-12-06)
- The app name is now "SHOWCASE" in capitals everywhere: header, all messages in 8 languages (replacing the local-script spelling), page titles, the installed-app name and the offline page.
- New faint logo watermark on every retailer and admin page (fixed in the middle, never catches taps, hidden when printing).
- The owner's logo is `frontend/public/logo.png` (white background made transparent, 600 px wide); if the file is missing the watermark shows nothing (no broken image).
- Service-worker cache bumped to v4 so the offline page picks up the new name; "logo" is now a reserved shop link.
- No logic change; 374 backend tests pass, typecheck, lint and build clean.

## Brand — choose the dashboard logo in admin Settings (owner request 2026-12-06)
- Two SHOWCASE logos in `frontend/public/logos/`: "gadgets" (default, the first logo) and "fashion" (clothes and gadgets); white backgrounds made transparent.
- Admin Settings has a "Logo (dashboard watermark)" card with both logos as picture options; only a SUPER_ADMIN can save, and the change is audited (`setting_brand_changed`).
- New public `GET /api/v1/brand` returns the chosen logo; the watermark loads it (remembered on the device so the next page shows it at once).
- Only known logo names are accepted (`invalid_setting` otherwise); "logos" is a reserved shop link.
- 1 new test (375 total); browser-checked at 360 px: switching the logo changes the retailer and admin watermark.

## Fix — demo data after separate accounts
- `scripts.seed_demo` now puts each demo shop on a RETAILER account (log in at `/retailer/login`) and marks it APPROVED; the Sharma number also gets a customer account.
- Before this fix the demo shops were created PENDING on customer accounts, so they did not show online and their owners could not log in to them.
- Checked on the QA database: `/sharma-electronics` and `/gupta-kirana` load, and +919876543210 has one customer and one retailer account.
- No app code change; 375 backend tests pass.
- Found while writing the Docker steps for local testing on Windows.

## Home page — SHOWCASE logo in the centre (owner request 2026-12-06)
- The first card on the home page now shows the logo chosen in admin Settings, centred, with the tagline under it.
- The page heading stays for screen readers and search engines (visually hidden while the logo shows).
- The watermark and the home logo share one helper (`lib/brand.ts`), so both follow the Settings choice.
- No backend change; 375 tests pass, typecheck, lint and build clean.
- Checked in the browser at 360 px and 1280 px: the card and buttons are centred.

## Local test accounts for every role + fixed OTP (owner request 2026-12-06)
- New `scripts/seed_roles.py` (refuses prod; safe to run again) creates the demo shops and one account per role: SUPER_ADMIN, SUPPORT, two customers (₹500 points + favourite + consent / none), approved BASIC/PRO/PREMIUM shops, a pending and a rejected shop.
- It prints the list of numbers with the right login page, five spare numbers for new signups, and the `TEST_PHONES` line for `.env`.
- With `SMS_PROVIDER=test` and `TEST_OTP_CODE=123456`, every listed number logs in with 123456 on a local `ENV=dev` (existing test-login mode; production still refuses it).
- `scripts/seed_demo.py` now exposes `seed(db)` so both scripts share it; README, `.env.example` and SPEC §12 explain the setup.
- 1 new test (376 total) checks each seeded account's role, wallet, favourite, approval state and the admin approvals list.

## Admin overview, users and shop reports (owner request 2026-12-06)
- Admins now land on `/admin` after login; it is an Overview: approval requests, users, shops per status/plan, plan income (this/last month, total, online vs manual) and marketplace counts.
- New Users tab: search by name/city/pincode (SUPER_ADMIN also by mobile number), and a user detail page with shops joined, recent bookings, wallet points and market items.
- Retailer detail now shows shop activity: products online, customers, bookings by status, rating, address and approval state; the old list moved to `/admin/retailers`.
- Full phone numbers only for SUPER_ADMIN, and each such view is saved in the audit log; SUPPORT sees masked numbers. Everything here is view only.
- 3 new tests (379 total): overview counts and access, user masking/search/audit, shop stats.

## One login for everyone; SUPER_ADMIN makes retailers (owner decisions 2026-12-06)
- Home shows the logo in the centre with Login and Sign up; everyone signs up as a normal user and gets the new user dashboard (`/dashboard`); `/retailer/login` now just redirects to `/login`.
- Login picks the account on the server: a retailer lands on the shop dashboard, an admin on `/admin`, a user on the dashboard (a new user first fills in the profile).
- SUPER_ADMIN "Make retailer" / "Remove retailer role" on Admin → Users (audited; refused for admins, open bookings or items on sale; old sessions end). Removing hides the shop as SUSPENDED, nothing deleted.
- A retailer's shop is live as soon as the form is saved and the free trial starts; the approvals list stays only for shops from the old flow. Migration `0018` (`users.retailer_granted_at`, SUSPENDED).
- 4 new tests (382 total); test accounts updated (9000000021 = retailer with no shop yet, 9000000022 = user to upgrade).

## Go live by the SUPER_ADMIN; no header links on Home (owner decisions 2026-12-06)
- A retailer's new shop is ready but not online until the SUPER_ADMIN switches Go live ON; the free trial starts then (not when the form is saved).
- Go live ON/OFF any time (`POST /admin/retailers/{id}/go-live`, audited `shop_live_on` / `shop_live_off`); OFF hides the shop, nothing deleted.
- Admin "Shop approvals" is now the "Go live" list with a Go live ON button; the shop page shows Go live ON/OFF with a switch; overview counts renamed.
- Retailer texts (waiting banner, setup note, plan and products notes) say "waiting for Go live" in all 8 languages; the Home page header shows no links.
- Tests updated (381 total): waiting shop hidden, no trial until Go live, ON/OFF/ON, SUPPORT refused, re-made retailer waits for Go live again.

## Home: logo on the page colour (owner request 2026-12-06)
- The white card behind the home logo is gone; the logo (transparent PNG) now sits directly on the page background.
- Login / Sign up buttons and the "just looking" link are unchanged and stay centred.
- CSS only (`.home-hero`); no other page uses it.
- Checked in the browser at 360 px and 1280 px.
- No backend change; tests unchanged (381).

## Home: tagline in capital letters (owner request 2026-12-06)
- The line under the home logo ("Your favourite local shops, online") now shows in CAPITAL LETTERS.
- Done with CSS (`text-transform: uppercase` on `.home-hero .muted`), so every language keeps its own text.
- Scripts without capital letters (Hindi, Bengali, etc.) look the same as before.
- Checked in the browser at 360 px.
- No backend change; tests unchanged (381).

## Home: tagline highlighted (owner request 2026-12-06)
- The capital-letter line under the home logo is now dark navy (the brand colour) and bold, instead of light grey.
- Slightly larger (15 px) so it reads clearly under the logo.
- CSS only (`.home-hero .muted`); no other page changes.
- Checked in the browser at 360 px.
- No backend change; tests unchanged (381).

## New tagline: "Trust like offline, speed like online" (owner request 2026-12-06)
- The home line under the logo is now "TRUST LIKE OFFLINE, SPEED LIKE ONLINE" (was "Your favourite local shops, online").
- Translated in all 8 languages (`tagline` key); still bold navy and in capitals where the script has them.
- The site description (browser / search preview) uses the new line too.
- Checked in the browser at 360 px.
- No backend change; tests unchanged (381).

## Header without the "SHOWCASE" text (owner request 2026-12-06)
- The "SHOWCASE" text link on the left of the header is removed on every page; the logo already carries the name.
- Header links and the language choice now sit on the right.
- The page title in the browser tab still says SHOWCASE.
- Checked in the browser at 360 px (home and nearby shops).
- No backend change; tests unchanged (381).

## Home: big "Shops near you" button (owner request 2026-12-06)
- The small "Just looking? See shops near you" link on the main page is now a third big button under Sign up: "📍 Shops near you".
- It opens the nearby shops page, as before; the button text uses the existing translated `discover` key in all 8 languages.
- The unused `home_browse` text is removed from the 8 language files.
- Checked in the browser at 360 px.
- No backend change; tests unchanged (381).

## Home: "Shops near you" button in capital letters (owner request 2026-12-06)
- The third main-page button now reads "📍 SHOPS NEAR YOU".
- Done with CSS (`.home-actions .caps`), so each language keeps its own text.
- Login and Sign up buttons are unchanged.
- Checked in the browser at 360 px and 1366 px.
- No backend change; tests unchanged (381).

## Shops near you: favourites first, 5 km nearby, shop search (owner request 2026-12-06)
- Logged-in customers see "My favourite shops" at the top, then "Shops within 5 km" (radius still choosable).
- Search box now finds shops by name or category (`q` on `/discovery/shops`); slug also matched for Hindi-script names.
- Favourites hidden while searching; guests see the nearby list directly; Products tab unchanged.
- New keys `searchShops`, `nearbyShops` in 8 languages (replace `categoryPlaceholder`).
- 1 new pytest (name, category, case, LIKE wildcards, slug, length limit).

## Retailer photo upload with plan photo limit (owner request 2026-12-06)
- Retailers upload shop photos (dashboard) and product photos (product form) from the phone; first photo is the main one.
- Phone shrinks the photo, server re-encodes as JPEG and removes EXIF (GPS); 2.6 MB test photo stored as ~400 KB.
- New plan feature `max_photos` (BASIC 2, PRO 4, PREMIUM 8), editable by SUPER_ADMIN on Admin → Plans; extra photos hidden after a downgrade.
- Migration `0019` (`shop_photos` table + defaults); a shop can only use its own uploads; 60 uploads/hour.
- 6 new pytest (compression/EXIF, retailer-only, plan limit, admin change, downgrade, other shop's photo).

## Audit fix P3-01 — no bookings in a shop that is not live
- New bookings need the shop to be Go live ON (APPROVED, not deleted) as well as a live plan.
- Discount requests on unlisted items need the same; Go live OFF / suspended shops get `shop_not_approved`.
- Bookings made while the shop was live can still be confirmed ("I bought it") or cancelled.
- SPEC §4.4 updated.
- 4 new pytest (PENDING, REJECTED, SUSPENDED shop with an active plan; confirm after Go live OFF).

## Audit fix P3-02 — booking limits per customer (owner OK 2026-12-06)
- A customer can hold at most 2 open bookings of one product and 5 open bookings in one shop.
- At most 20 bookings in any 24 hours; the booking endpoint also allows 30 attempts per hour per account.
- Counts run under the customer's wallet row lock, so fast double taps cannot slip past the limit.
- Clear messages in 8 languages; SPEC §4.4 updated.
- 5 new pytest (product, shop, expired-not-open, 24-hour limit, HTTP 429).

## Audit fix P6-02 — no GPS or phone numbers in server logs
- API access logs now show only the path and parameter names, e.g. `/discovery/shops?lat=…&lng=…`.
- Customer GPS, admin phone searches and search words no longer get stored in logs (DPDP).
- New `app/core/log_privacy.py` filter on `uvicorn.access`, installed once when the app starts.
- Checked on a real uvicorn run: the log line shows `lat=…&lng=…&q=…`.
- 3 new pytest; SPEC §8 updated.

## Audit fix P5-02 — server name hidden
- The API no longer answers with `server: uvicorn`, so outsiders cannot easily see which server software runs.
- Done with uvicorn `--no-server-header` in `docker-compose.yml`.
- The web app already hid `x-powered-by`.
- 1 new pytest checks that the compose command keeps the flag.
- SPEC §8 updated.

## Audit fix P12-02 (part) — readiness check and auto restart
- New `GET /health/ready`: answers 200 only when Postgres and Redis both work. Otherwise it answers 503 and gives no internal details.
- `docker-compose.yml`: every service has `restart: unless-stopped`, so it comes back after a crash or a server reboot.
- API and Redis have healthchecks; the API waits for healthy Postgres and Redis.
- Monitoring and alerts come in a later fix (B list).
- 3 new pytest (ready ok, Redis down → 503 without leaking details, compose policy); SPEC §8 updated.

## Audit fix P6-04 — old login records are deleted
- Each login keeps a row (device name, times) in the database. These rows used to stay forever.
- A new daily job (03:50 UTC) deletes a login row one day after its token expired (DPDP: keep data only as long as needed).
- Revoked tokens that have not expired yet are kept, so stolen-token reuse is still caught.
- 1 new pytest (kept at 23h, deleted after 24h, live device keeps working).
- SPEC §8 updated.

## Audit fix P7-01 — unused shop photos are cleaned up
- Photos a retailer uploaded but never saved on the shop or a product used to stay in the database forever.
- A daily job (03:55 UTC) now deletes such uploads once they are a day old.
- Photos on hidden or removed products are kept, so a product that comes back still has its photo.
- 1 new pytest (shop, product, hidden-product and fresh uploads stay; only the unused old one goes).
- SPEC §4.2a updated.

## Audit fix P5-03 — no photos from other websites
- Shop and product photos must now be photos uploaded to SHOWCASE; an outside `https://` link is refused (422).
- Old outside links saved earlier are no longer sent to anyone (storefront, discovery, favourites, owner view).
- An outside photo let that website see every visitor's IP address and time (tracking).
- 2 pytest (refuse links incl. a marketplace photo path; old links hidden on storefront and owner view).
- SPEC §4.2a updated.

## Audit fix P5-01 — general per-IP request limit
- Each visitor IP may make up to 600 API calls per minute. Above that the API answers 429 with "try again in 60 s".
- Health checks are never limited.
- The web app's own server and other private/Docker addresses are not counted, so shop pages keep working for everyone.
- If Redis has trouble, requests still go through. Setting: `IP_REQUESTS_PER_MINUTE` (documented in `.env.example`).
- 2 new pytest (limit, Retry-After, security headers, health exempt, next minute; internal IPs); SPEC §8 updated.

## Audit fix P11-01 — npm tool updates
- `npm audit fix` updated developer tools only (no `--force`, no major version jumps); the live app's packages had 0 issues before and after.
- This also fixed a new critical `cross-spawn` issue that affects Windows developer machines.
- `npm audit` now reports 0 vulnerabilities (it was 8: 1 critical, 7 moderate).
- Typecheck, lint (same 14 warnings as before, 0 errors) and production build pass.
- Only `frontend/package-lock.json` changed.

## Audit fix P10-01 — faster home page
- The logo is now served as WebP (~54 KB instead of ~230 KB PNG). Old cached `.png` links are switched to `.webp` automatically.
- The home page keeps space for the logo and the three buttons from the first paint, so the page no longer jumps.
- Lighthouse (home, mobile): performance 75 → 90–91, layout shift (CLS) 0.18 → 0.055, page weight 482 KB → 305 KB.
- `/api/v1/brand` returns `.webp`; the pytest brand checks were updated.
- SPEC §8 (brand) updated.

## Audit fix P11-02 — backend lockfile and one Python version
- New `backend/requirements.lock` and `requirements-dev.lock`: exact versions with download hashes, the same versions the tests passed with.
- The Docker image installs with `--require-hashes`, so every build is the same and a tampered package is refused.
- The Docker image now uses Python 3.13 like the tests (it used 3.12).
- Checked: a fresh Python 3.13 environment from the lockfile passes all 409 pytest. README and SPEC §8 updated.
- Docker is not available in this sandbox, so the image build itself is checked on your machine with `docker compose up --build`.

## Audit fix P11-03 — CI on GitHub
- New `.github/workflows/ci.yml` runs automatically on every push and pull request.
- Backend: all pytest on a fresh PostGIS 16 database, installed from the hash-pinned lockfile.
- Frontend: typecheck, lint, production build and `npm audit` for the packages users get.
- Secret scan: gitleaks over the whole git history (the check that could not run in this sandbox).
- No secrets needed; SPEC §12 updated. The first run happens on GitHub after this push.

## Audit fix P6-03 — app uses a limited database login
- The app used to log in to Postgres as the superuser. A bug or SQL injection could then drop tables or read server files.
- Now only migrations use the owner login. The API and worker use `APP_DB_USER`, which can only read and write rows. It cannot create or drop tables, cannot create logins, cannot change the schema version, and cannot change or delete money/audit history.
- `scripts/grant_app_role.py` creates or refreshes this login on every `docker compose up`. New `.env` lines: `APP_DB_USER`, `APP_DB_PASSWORD`.
- Checked on the QA data: health, discovery, login, wallet, shop page, favourites add/remove all work with the limited login.
- 6 new pytest (rows yes; DDL, TRUNCATE, file read, role creation, ledger change all refused); SPEC §8 updated.

## Audit fix P12-01 — automatic daily backups
- New `backup` service in docker-compose: one database backup a day, plus one right after it starts.
- Each backup is checked before it counts; backups older than 14 days are deleted; `LAST_OK` shows the last good one.
- `BACKUP_HOST_DIR` can point at a OneDrive / Google Drive folder, so a copy is also kept off the computer.
- Backup files can never be committed (`.gitignore`). Simple restore and monthly drill steps are in `docs/BACKUP_RESTORE.md`.
- Tested on QA: backup ok, failed run leaves no half file, old files deleted, restore gave identical counts. 1 new pytest; SPEC §8 updated.

## Audit fix P12-02 — monitoring of the whole system
- New `GET /health/full`: database, Redis, background jobs and daily backup. Answers 503 and names the broken part.
- New job every 5 minutes leaves a heartbeat. If worker or scheduler stop, `/health/full` says `jobs: stale` within 15 minutes.
- The API can read the backup folder (read-only). A missing backup for 26 hours shows `backup: stale`.
- `docs/MONITORING.md`: 10-minute setup of a free uptime monitor with SMS/email alerts, and what each status means.
- 1 new pytest (heartbeat ok/stale, backup off/down/ok/stale, Docker check unaffected); SPEC §8 updated.

## Audit fix P6-01 (part 1) — download my data, delete my account (owner rules 2026-12-06)
- Profile → "Your data": download one JSON file with everything SHOWCASE keeps about you; "Delete my account" asks you to type DELETE and shows your points, open bookings and the undo date.
- Delete = logged out, open bookings cancelled with points back, hidden from shops, marketplace and reviews; points frozen. Logging in again within 120 days brings everything back.
- After 120 days a daily job removes name, number, address, links, marketplace items and review texts, and sets the points to 0 with a ledger entry; bookings and wallet entries stay as "Deleted user".
- Migration 0020 (new booking status, ledger type, retailer request column); new strings in 8 languages; SPEC §4.14 + §4.4.
- 4 new pytest (export only own data + limit; delete/hide/restore at 119 days; purge at 120 days + 1 s with ledger sum 0; late login); checked in Chromium on QA.

## Audit fix P6-01 (part 2) — shop deletion request, privacy page, grievance officer
- Shop dashboard: "Delete shop account" sends a request (can be cancelled); the shop stays online until the SHOWCASE team acts.
- Admin: Overview shows how many shops asked; Retailers has an "Asked to delete" filter; the shop page shows a warning banner.
- New public `/privacy` page in simple words (marked: final legal text by the lawyer), linked from profile and login/signup.
- Admin Settings → Grievance Officer (name, email, phone); `/privacy` shows "to be announced" until it is filled. Strings in 8 languages.
- 2 new pytest (request/cancel + admin views + customers blocked; grievance placeholder, validation, SUPER_ADMIN only); SPEC §4.14.

## Account & privacy moved one tap away, "talk to us first" before delete (owner request 2026-12-07)
- Profile no longer shows the data card; a small "Account & privacy" link at the bottom opens `/profile/privacy`.
- "Delete my account" is now a small text link; it first shows "Is something wrong?" with WhatsApp/Call buttons, points, bookings and the 120-day rule, then "Keep my account" or "Continue to delete" (type DELETE).
- Admin Settings → new "Customer support" card (WhatsApp, phone); empty = no buttons. Privacy page now says where the options are.
- Kept within DPDP s.6(4) / CCPA dark-pattern rules: nothing hidden, two honest steps, no forced reason. Strings in 8 languages.
- 1 new pytest (support contact: SUPER_ADMIN only, number checks, WhatsApp link, empty hides); SPEC §4.14; checked in Chromium.

## About and Terms pages (owner request 2026-12-07)
- New public `/about` (what SHOWCASE is, how it works, for shop owners, company) and `/terms` (plain-language summary, lawyer writes the final text).
- About · Terms · Privacy links at the bottom of every page except admin, visible on the home screen without scrolling.
- Terms list only the app's real rules (points, 24-hour bookings, limits, shop responsibility, marketplace, plans with no refund, misuse, complaints).
- Admin Settings → "Company details" (name, address, email, court city); placeholder text until filled. Strings in 8 languages.
- 1 new pytest (company details: SUPER_ADMIN only, checks, shown via /legal); SPEC §4.15; checked in Chromium (English, Hindi, 320 px).

## Test server: home page no longer jumps to the dashboard (owner request 2026-12-07)
- On the test server (TEST MODE strip) a logged-in person now sees the home page with "Go to my dashboard" and "Logout".
- The real app (production) is unchanged: a logged-in person still goes straight to their dashboard.
- Uses the existing `/app-info` test-mode flag, so nothing extra to set up.
- New string in 8 languages; SPEC §3 updated.
- Checked in Chromium: logged-in user stays on home, the button opens the dashboard; full pytest run before commit.

## "Shops near you" needs location (owner decision 2026-12-07)
- If the browser location is blocked or unavailable, "Shops near you" shows "Location is needed" (how to allow it + Try again) and no list.
- The pincode/city list on that page is gone; while the browser popup is unanswered the page waits.
- Not blocked: shop link/QR, favourites, bookings, wallet, profile, marketplace, shop setup. Only the browser's own popup is used.
- New strings in 8 languages; SPEC §4.8 updated; API unchanged (pincode fallback stays for other callers).
- Checked in Chromium: allowed → shops; denied → blocked, 0 API calls; allow + Try again → shops; other pages open.

## Without location: no suggestions, but shop search works (owner decision 2026-12-07)
- Location blocked: "Shops near you" shows no nearby list, favourites, radius or product tab — only a note and the shop search box.
- Typing 2+ letters searches shops by name or category (same visibility rules as before, using the profile pincode/city).
- Note text: "Turn on location to see shops near you… you can search a shop by name or category" + how to allow + Try again.
- Location allowed: page unchanged. New string in 8 languages; SPEC §4.8 updated; API unchanged.
- Checked in Chromium: blocked → empty until search, "kirana" finds the shop, 1 letter shows nothing; allowed → suggestions as before.

## Without location: favourite shops still show (owner decision 2026-12-07)
- With location blocked, "Shops near you" now also lists the customer's favourite shops ("My favourite shops").
- Still no nearby suggestions, radius or product tab; shop search by name or category works as before.
- The "Shops within N km" heading is hidden when there is no location.
- SPEC §4.8 updated; no new strings, API unchanged.
- Checked in Chromium: blocked → note, search box, favourite shop shown; search still finds shops.

## Privacy notice: shop suggestions and no ad trackers (owner request 2026-12-07)
- New line: with contact consent, a joined shop may get you as a suggestion from views, favourite and WhatsApp/Call taps (last 30 days); turning consent off stops it.
- New line: SHOWCASE shares no data with advertising companies and has no Facebook, Google or other ad trackers (checked in the code).
- The consent checkbox is quoted with its exact Profile wording in each of the 8 languages.
- SPEC §4.14: any future tracker or data sharing must update this notice first.
- Checked in Chromium (English and Hindi); full pytest run before commit.

## Retailer is called "Partner" on screen (owner request 2026-12-08)
- Admin pages: "Partners" tab and list, "Make Partner" / "Remove Partner role", plans, rewards, reviews, approvals and shop notes now say Partner.
- Shop-owner texts in all 8 languages (signup, login messages, About "For Partners", no-favourites note) say Partner / पार्टनर in each script.
- Admin-facing backend error messages say Partner; error codes are unchanged.
- Code, URLs, API, audit names and database stay "retailer" (SPEC §3).
- Checked in Chromium (admin list, user page, signup); full pytest run before commit.

## Partner types: Product, Services, Manufacturer + add new (owner request 2026-12-08)
- New `partner_types` table (migration 0021) with the 3 built-in types; each shop has one type, chosen by the Partner in the shop form.
- Old shops start with no type; the Partner dashboard asks once until they pick one (8 languages).
- SUPER_ADMIN adds, renames or hides types in Admin → Settings (no delete; audited); SUPER_ADMIN can change a shop's type.
- Admin Partners list shows the type and filters by it; customers never see it (SPEC §3).
- 6 new pytest tests (choice, hidden type, SUPER_ADMIN only, filter, audit); checked in Chromium; 431 tests pass.

## Download / delete moved into the privacy policy (owner request 2026-12-10)
- Profile no longer shows the "Account & privacy" link; nothing about deleting is on the profile screen.
- Privacy policy → "Your rights" now holds "Download my data" and the small "Delete my account" link (same "talk to us first" + type DELETE steps).
- Logged-out visitors get a login button that returns to /privacy#rights; Partner accounts are pointed to their shop dashboard.
- Old /profile/privacy link opens /privacy#rights; "Your rights" text updated in all 8 languages (SPEC §4.14).
- The footer "Privacy" link on every page keeps it reachable (DPDP); checked in Chromium; full pytest run before commit.
