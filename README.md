<div align="center">

<img src="hotel_suite/public/images/hotelsuite-logo.svg" width="72" alt="HotelSuite logo">

# HotelSuite

**Hotel property management for Frappe**

Drag-and-drop Room Rack · Reservations with Rate Plans and Policies · Guest Folios with Split Billing · Automatic Night Audit · Housekeeping Board · Online Booking Engine

![Frappe](https://img.shields.io/badge/Frappe-v14%20%7C%20v15%20%7C%20v16-0089FF?logo=frappe&logoColor=white)
![ERPNext](https://img.shields.io/badge/ERPNext-optional-2F9E44)
![Socket.io](https://img.shields.io/badge/Realtime-Socket.io-010101?logo=socketdotio&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

</div>

---

HotelSuite runs the front office, the cashier's desk and housekeeping of a hotel (or a group of hotels):
- **The front desk** books rooms with rate plans, seasons and cancellation policies, assigns rooms by dragging bookings on a **Room Rack**, and checks guests in and out from a **Front Desk** page.
- **Billing** keeps every stay on **guest folios**. Charges can be routed to a company, transferred between folios, split or voided, and each settled folio closes with an invoice number.
- **The night audit** closes each business day. It posts room charges, packages, extras and city tax, marks no-shows with the policy's fee, records occupancy, ADR and RevPAR, and moves the hotel's business date on. It can run on its own after midnight.
- **Housekeeping** works from a live **Housekeeping Board**: tasks are planned every night, shared between attendants by floor and workload, and inspected. Minibar items are charged to the guest's folio.
- **Guests** book online at `/book-a-room`, then view, cancel or check in online from the link in their confirmation email.

It runs on **plain Frappe**. When **ERPNext** is installed as well, each night audit can be booked as one draft **Journal Entry** (guest ledger, city ledger, income and tax accounts).

## Table of contents

- [Features](#features)
- [How a stay flows](#how-a-stay-flows)
- [Modules and DocTypes](#modules-and-doctypes)
- [Installation](#installation)
- [Getting started](#getting-started)
- [Prices, folios and statistics: the maths](#prices-folios-and-statistics-the-maths)
- [The night audit](#the-night-audit)
- [Real-time events](#real-time-events)
- [Online booking and guest self-service](#online-booking-and-guest-self-service)
- [Roles and permissions](#roles-and-permissions)
- [Reports, screens and dashboard](#reports-screens-and-dashboard)
- [Automation](#automation)
- [Business rules](#business-rules)
- [ERPNext integration (optional)](#erpnext-integration-optional)
- [API](#api)
- [Running tests](#running-tests)
- [Project structure](#project-structure)
- [Technical highlights](#technical-highlights)
- [Roadmap](#roadmap)
- [License](#license)

## Features

### Room Rack (tape chart)
- Rooms down the side, grouped by room type with **free rooms counted for every night**; days across the top, with today's business date and weekends shaded
- A bar for every stay, coloured by status (tentative, confirmed, in house, checked out). Bars run from mid-day to mid-day, so back-to-back stays share a day the way they do in a real hotel
- **Drag a bar to another room** to assign or change it, or **sideways to move the dates** of an upcoming stay (the number of nights is kept; new nights are priced from the rate plan). In-house guests can only be moved to another room, with a reason
- Unassigned bookings wait in a side panel: **drop one on a room** to assign it. A room of another type asks for an upgrade reason; the booked type is still charged
- Out-of-order blocks show as hatched bars. Click an empty day to start a booking for that room and night
- **Live**: every change on any screen refreshes the rack within a second (Socket.io)

### Reservations and rates
- **Rate plans** with seasons per room type: weekday and weekend rates, extra adult and child prices, minimum stay, stop-sell dates. Shorter seasons win over longer ones, so a Christmas row inside a Winter row applies on its dates
- **Derived plans** (e.g. Non-Refundable = Best Available −12%), chained up to five levels, and **packages** such as breakfast, either included in the rate (moved out of room revenue) or charged on top
- **Cancellation policies**: free cancellation until N hours before check-in, then a fee (first night, a percentage, the full stay or a fixed amount), a no-show fee, and a deposit rule with its due date. Each booking keeps the policy it was sold with, written out in plain words
- Every booking keeps its **nightly prices**, so later rate changes never move a price the guest agreed to. A booking is only re-priced when its room type, plan, guests or manual rate change
- **Live quote** on the form (total, packages, policy and any rule the stay breaks), plus a hint of how many rooms of the type are free
- Guest profiles are created from the booking (matched by email or phone) and carry ID documents, preferences, VIP flags, a do-not-book list and stay history
- **Companies** and travel agents with negotiated rate plans, commission and direct billing
- Tentative holds with an expiry date, accompanying guests, recurring or one-off **extras** (parking, extra bed), and **billing instructions** that route charge groups to another folio
- A **Calendar view** of all stays: drag a booking to move it, or stretch it to change the departure

### Front desk
- Today's **arrivals**, **in-house guests** and **departures**, each with room readiness, deposit status, online check-in and folio balance
- One-click actions: assign a room, **check in** (picks a clean room, records the guest's ID), **move room**, post a charge, take a payment, **check out**, mark a **no-show**
- Check-out posts any night still due, shows each folio's balance with a payment line, settles and closes them with invoice numbers, and leaves the room dirty with a departure clean for housekeeping
- The day's numbers: occupancy, rooms occupied, arrivals and departures still to do, vacant and ready rooms, dirty rooms, out of order

### Guest folios and split billing
- Up to **four open folios per stay** (windows): folio 1 is the guest's, the others are opened by billing instructions (e.g. room and city tax to the company) or by hand
- **Post charges** and **take payments** (refunds as negative payments), with taxes worked out per charge code. Inclusive or exclusive tax, several taxes per charge, and a tax summary per folio
- **Transfer** lines to another folio, even another guest's room. **Split** a charge by percentage or amount, onto the same or another folio. **Void** mistakes of the current business day, or post a **correction** (managers and night auditors) for days already audited
- Posted lines can never be edited. Folios close only at a zero balance, take a sequential **invoice number** and can be reopened by a manager with a reason
- **Direct billing** (city ledger) for companies that allow it; deposits paid before arrival show on the booking

### Night audit
- **Pre-audit checks** on the form: what will stop the audit (guests due out still in house, arrivals not checked in when no-shows are not automatic, running too early) and what it will do
- Releases tentative holds whose guests did not arrive, marks no-shows with the policy's fee, then **posts the night** to every in-house folio: the room, the packages, the extras and city tax, following each stay's billing instructions
- Records **occupancy, ADR, RevPAR**, revenue by charge, payments by method, arrivals (and walk-ins), departures (and early ones), no-shows, cancellations and open folio balances
- Prepares tomorrow: occupied rooms go dirty, unfinished tasks close, and the next day's cleaning plan is created and shared between attendants
- **Runs automatically** after midnight at a set time (optional), and catches up if the hotel is a few days behind
- Prints as a one-page **Night Audit Report**

### Housekeeping
- **Housekeeping Board**: every room as a tile coloured by status (dirty, cleaning, clean, inspected), with who is in it, who is arriving, VIPs, today's task and its attendant. Filter by status, departures, arrivals or attendant
- **Daily plan**: departure cleans for guests leaving and vacant dirty rooms, stayover cleans every N nights. Arrival rooms and VIPs get high priority
- **Fair assignment**: tasks are shared between the attendants on duty by **credits** (a departure clean is worth more than a stayover). Each attendant's usual floors come first, rooms of a floor stay together, and nobody goes over their daily limit while others have room
- Tasks with **checklists**, timing and **inspections**. A failed inspection sends the room back to the attendant and is counted in their performance
- **Minibar** items entered on a task are charged to the guest's folio when it is finished
- **Out-of-order and out-of-service** room blocks (out-of-order rooms leave the inventory), and a **Lost and Found** register that links each item to the room's last guest
- Room attendants only see their own rooms and tasks

### Online booking engine
- `/book-a-room`: dates and guests, then every room type that is free with each public rate plan's total, average per night, meal plan, cancellation terms and deposit. "Only 2 left" appears when a type runs low
- Booking creates the guest profile and the reservation (confirmed or tentative, as set), sends a confirmation, and tells the front desk
- `/my-booking?token=…`: the guest's booking, **online check-in** (ID, nationality, address, arrival time) and **cancellation** with the fee worked out on the spot

## How a stay flows

```mermaid
flowchart LR
    A[Booking<br/>desk, phone, website] -->|rate plan prices every night| B[Tentative / Confirmed]
    B -->|Room Rack: drag to a room| C[Room assigned]
    B -.->|hold expires| X[Cancelled]
    B -.->|cancel: policy fee| X
    C -->|arrival day, clean room, ID| D[Checked In]
    B -.->|did not arrive| N[No Show + fee]
    D -->|every night| E[Night Audit posts room, packages, extras, city tax]
    E --> D
    D -->|charges, payments, transfers, splits| F[Guest Folios]
    D -->|folios settled| G[Checked Out]
    G --> H[Folios closed with invoice numbers]
    G --> I[Room dirty: departure clean]
    I -->|attendant finishes, supervisor inspects| J[Room ready]
```

## Modules and DocTypes

| Module | DocTypes |
|---|---|
| **Hotel Setup** | HotelSuite Settings, Hotel Property, Room Type, Room Amenity, Guest Room, Charge Code, Hotel Tax, Hotel Payment Method (+ Room Type Amenity, Charge Code Tax) |
| **Revenue Management** | Rate Plan, Cancellation Policy, Booking Channel, Hotel Company (+ Rate Plan Rate, Rate Plan Inclusion) |
| **Front Office** | Hotel Guest, Room Reservation (+ Reservation Night, Reservation Extra, Reservation Routing, Reservation Guest, Reservation Room Move) |
| **Guest Billing** | Guest Folio, Night Audit (+ Folio Transaction, Folio Tax, Night Audit Revenue, Night Audit Payment) |
| **Housekeeping** | Housekeeping Task, Housekeeping Attendant, Room Block, Lost and Found Item (+ Housekeeping Checklist Item, Housekeeping Task Minibar) |

That is 35 DocTypes, plus 3 desk pages, a calendar view, 8 script reports, 8 number cards, 4 dashboard charts, 4 print formats, 2 web pages, 4 email templates and a workspace.

## Installation

Use the branch that matches your bench:

| Branch | Frappe | ERPNext (optional) | Python |
|---|---|---|---|
| [`version-16`](https://github.com/usama425/HotelSuite/tree/version-16) | v16 | v16 | 3.14 |
| [`version-15`](https://github.com/usama425/HotelSuite/tree/version-15) | v15 | v15 | 3.10 or newer |
| [`version-14`](https://github.com/usama425/HotelSuite/tree/version-14) | v14 | v14 | 3.10 or newer |

```bash
cd ~/frappe-bench

# get the app (the branch must match your Frappe version)
bench get-app https://github.com/usama425/HotelSuite --branch version-16

# install on any site (ERPNext is optional)
bench --site your-site.local install-app hotel_suite
bench build --app hotel_suite
bench --site your-site.local migrate
```

Requirements:
- Frappe v14, v15 or v16, with the socket.io server and the scheduler running (both are part of every standard bench)
- ERPNext v14, v15 or v16, optional

On install, HotelSuite creates:
- **Roles**: Hotel Manager, Front Desk Agent, Night Auditor, Housekeeping Supervisor and Room Attendant
- **Property**: "Main Hotel" (code MH), check-in from 14:00, check-out by 12:00, its business date set to the install date
- **19 charge codes**: room, breakfast, restaurant, bar, room service, four minibar items, laundry, spa, telephone, airport transfer, parking, extra bed, late check-out, cancellation/no-show fee, city tax and miscellaneous
- **Payment methods**: Cash, Credit Card, Debit Card, Bank Transfer, Direct Bill and Online Prepayment
- **Booking channels**: Walk-in, Phone, Email, Hotel Website, Online Travel Agency (15% commission), Travel Agent (10%) and Corporate
- **Cancellation policies**: Flexible (48 hours), Moderate (7 days, 50% late fee, first-night deposit) and Non-Refundable
- **Rate plans**: Best Available Rate, Bed and Breakfast (breakfast charged on top), Non-Refundable Saver (−12%) and Corporate (−15%, breakfast included, companies only). Until you add seasons they price from each room type's rack rate
- 12 room amenities and **HotelSuite Settings** filled with sensible defaults

## Getting started

1. Open **HotelSuite** from the apps screen (the sidebar on v14), or go to `/desk/hotelsuite`.
2. To try everything at once, open **HotelSuite Settings** and click **Load Sample Data**. It builds a 30-room hotel with 5 room types, seasonal rates, VAT and a tourism levy, city tax, companies, 15 guests and 3 attendants. It then plays three days through the real flows: check-ins, charges, a minibar posting from housekeeping, payments, check-outs, a no-show, a cancellation and three night audits. You arrive on today's business date with arrivals waiting, a guest due out, guests in house, future bookings and a room out of order.
3. For your own hotel: rename the **Hotel Property** details, add **Room Types** (occupancy, rack rate, amenities) and **Guest Rooms**, then **Hotel Taxes** on your **Charge Codes**.
4. Give the **Best Available Rate** its seasons, and adjust the other rate plans and the **Cancellation Policies**.
5. Add **Housekeeping Attendants** (link their users for the board) and check the night audit and housekeeping rules in the settings.
6. Work from the **Front Desk** and **Room Rack** pages, keep the **Housekeeping Board** open in the housekeeping office, and create a **Night Audit** at the end of each day (or switch on the automatic audit).

## Prices, folios and statistics: the maths

All of these are pure functions in `utils/calculations.py`, unit tested without a database. Money rounds half up, as on an invoice.

### Nightly price

```
row         = the most specific season of the room type that covers the night (dated beats open-ended, shorter beats longer)
base        = row.weekend_rate on weekend nights (if set), else row.rate; the room type's rack rate when no row applies
extra       = adults over the included guests × extra-adult price
            + children not covered by the included places × child price
rate        = (base + extra) × (1 + adjustment%)        adjustment = chained derived-plan percentages
```

A chain of derived plans combines as `(1 + a₁)(1 + a₂)… − 1`, so −10% of a +20% plan is +8%. The minimum stay of a season applies to stays arriving in it.

### Packages

```
included package  → posted under its own charge; room revenue = rate − included packages (never below 0)
package on top    → posted under its own charge, in addition to the rate
per adult | per person (adults + children) | per room, every night
```

### Taxes

```
inclusive:  net = gross ÷ (1 + Σ rates);  tax_i = net × rate_i;  the last tax absorbs the rounding
exclusive:  tax_i = net × rate_i;          gross = net + Σ tax_i
city tax:   amount × persons | adults | 1 per night, posted by the night audit
```

Net plus taxes always equals the gross to the cent, and rebates (negative charges) split the same way.

### Cancellation, no-show and deposit

```
free until  = arrival date at check-in time − free-cancellation hours
fee         = 0 before that; after it the policy's rule over the nightly prices:
              first night | percent of stay | full stay | fixed amount (never more than the stay)
non-refundable: any cancellation or no-show is charged the full stay
deposit due = min(booking date + due days, arrival date)
```

### Folios

```
charges  = Σ non-void charge lines (tax included)        payments = Σ non-void payments (refunds negative)
balance  = charges − payments                              a folio closes only at a zero balance
split    = by percent (0–100, exclusive) or amount (smaller than the charge, same sign); taxes re-split on both parts
routing  = an exact charge-group line wins, then "All Charges", else folio 1
```

### Occupancy, ADR and RevPAR

```
rooms to sell = rooms − rooms out of order
occupancy %   = rooms occupied ÷ rooms to sell × 100
ADR           = room revenue ÷ paid rooms occupied (complimentary rooms left out)
RevPAR        = room revenue ÷ rooms to sell
```

### Business date and audit timing

The hotel works on a **business date**, not the calendar date. A guest arriving at 1 a.m. still belongs to the day before until the night audit closes it.
- A manual audit can close the business day once the calendar has moved past it, or on the same day after the earliest audit time (default 20:00). It can never run ahead of the calendar.
- The automatic audit closes yesterday's business day at the audit time (default 03:00), or at once if the hotel is more than a day behind.

### Housekeeping assignment

Tasks go out high priority first. Each task goes to the attendant with the lowest score:

```
score = (over the daily limit?, works this floor? usual / any / other, credits so far + 2 if it would start a new floor, name)
```

Rooms of a floor stay together, attendants' usual floors come first and loads even out.

## The night audit

Submitting a Night Audit runs these steps in one transaction. Either everything happens or nothing does.

1. **Arrivals that did not come.** Tentative holds for guests who did not arrive are released. Confirmed guests become **No Show** and are charged the policy's no-show fee (or the audit stops, if automatic no-shows are off).
2. **Guests who should have left.** The audit stops, or extends each stay by one night, as set.
3. **The night's charges.** For every in-house stay it posts the room (minus included packages), the packages, the extras due and city tax to the folios the billing instructions name, and marks the night as posted.
4. **The day's figures.** It records occupancy, ADR, RevPAR, room and other revenue, tax, revenue by charge code, payments by method, arrivals, walk-ins, departures, early departures, no-shows, cancellations, guests in house and open folio balances.
5. **Tomorrow.** Occupied rooms go dirty, room blocks are refreshed, unfinished tasks close, the business date moves on, and tomorrow's housekeeping plan is created and assigned.

A business day can be closed only once, and an audit cannot be cancelled.

## Real-time events

| Event | Published when | Listened to by |
|---|---|---|
| `hotel_rack_update` | a reservation is saved, moved or deleted; a room block changes; a night audit is submitted | Room Rack, Front Desk, Housekeeping Board |
| `hotel_housekeeping_update` | a room's housekeeping or service status changes; a task is created, assigned or updated | Housekeeping Board, Room Rack, Front Desk |
| `hotel_alert` | a personal notification (new online booking, online check-in, failed inspection, overdue deposit, audit problems) | every desk page (pop-up with a link) |

Events are published **after the transaction commits**, and pages debounce bursts into a single refresh.

## Online booking and guest self-service

- `/book-a-room` searches free room types and their public rate plans (not company plans) for the dates and guests. It respects the bookable window, the longest online stay and the same-day cut-off. Online bookings never overbook.
- The booking re-checks the price (if it changed since the search, the guest is asked to search again), creates or matches the guest profile, and creates the reservation. It is **Confirmed** or **Tentative** depending on the settings.
- The confirmation email links to `/my-booking?token=…`, where the guest can **check in online** and **cancel** (the fee is shown before they confirm). The token is a random 32-character secret; booking names are never accepted.
- Every guest endpoint is **rate limited per IP**: 60 searches, 10 bookings, 10 online check-ins and 5 cancellations an hour.

## Roles and permissions

| Role | Can do |
|---|---|
| **Hotel Manager** | Everything: setup, rates and policies, waive fees, reopen folios, post corrections, book audits in accounts |
| **Front Desk Agent** | Reservations, guests, companies, folios (charges, payments, transfers, splits, voids), check-in/out, room moves, room blocks, lost and found |
| **Night Auditor** | Everything the front desk does, plus night audits, corrections on audited days and posting room or city-tax charges by hand |
| **Housekeeping Supervisor** | Rooms' status, tasks (plan, assign, inspect), attendants, room blocks, lost and found |
| **Room Attendant** | Their own tasks only (start, finish, checklist, minibar, issues), plus lost and found |

Row-level rule: room attendants only see and change housekeeping tasks assigned to them (a `permission_query_conditions` plus `has_permission` hook). Every desk endpoint re-checks the user's permission on the document it changes.

## Reports, screens and dashboard

**Script reports**
| Report | What it shows |
|---|---|
| Hotel Occupancy Forecast | Night by night: rooms to sell, booked, tentative, free, occupancy %, arrivals, departures, room revenue on the books, ADR (with a chart) |
| Hotel Arrivals and Departures | The day's arrivals, departures or in-house list with rooms, rates, balances, ETA and requests |
| Hotel Cancellations and No-Shows | Cancellations and no-shows in a period: notice given, stay value lost, fees charged or waived |
| Hotel Booking Channel Analysis | By channel, rate plan, company or room type: bookings, room nights, revenue, ADR, lead time, length of stay, cancellation rate, no-shows, commission |
| Hotel Revenue Analysis | Revenue posted by charge group, charge or business day: net, tax, gross and share |
| Hotel Guest Ledger | Open folios and what is still owed, in house and by guests who have left |
| Hotel Daily Statistics | Each audited day: occupancy, ADR, RevPAR, revenue, payments and movement, with period totals |
| Housekeeping Performance | Per attendant: cleans by kind, credits, minutes per clean, inspections passed and failed |

**Desk pages**: Room Rack, Front Desk and Housekeeping Board, plus a Calendar view of reservations.

**Workspace "HotelSuite"**:
- 8 number cards: occupancy today, expected arrivals and due-outs (all on the business date), rooms occupied, dirty rooms, rooms out of order, open folio balance and open housekeeping tasks
- 4 charts: occupancy trend, room revenue, bookings by channel and rooms by housekeeping status
- Shortcuts and module links

**Print formats**: Guest Folio / Invoice (charges and payments columns, tax summary, amount in words), Registration Card (guest, ID, stay, terms, signature), Booking Confirmation (nightly prices, totals, deposit, policy) and Night Audit Report.

## Automation

| Schedule | Job |
|---|---|
| Every 15 minutes | Run the automatic night audit when it is due (when switched on); notify managers and night auditors if it stops |
| Hourly | Release tentative holds whose hold date has passed |
| Daily | Pre-arrival emails inviting guests to check in online |
| Daily | Tell the front desk about deposits that are overdue (once per booking) |
| Daily | Refresh rooms' out-of-order / out-of-service flags and complete finished blocks |

## Business rules

- A room holds one stay at a time. A guest leaving on the 12th does not clash with one arriving on the 12th.
- A room type cannot be sold beyond its rooms, minus rooms out of order, plus its overbooking allowance. The room type row is locked while a booking is checked, so two clerks cannot sell the last room twice, and online bookings never overbook.
- Out-of-order rooms cannot be booked, and a room cannot be blocked over nights that are already booked.
- Guests must fit the room type (adults, children, total). Bookings cannot arrive before the business date, and stays are limited to the longest stay in the settings.
- Rate plans enforce their stay window, minimum and maximum stay, booking lead time and closed dates. Company plans need a company.
- A room of another type than the one booked needs a reason, and the booked type is still charged.
- Statuses change only through the actions (confirm, check in, check out, cancel, no-show). Checked-out, cancelled and no-show bookings are locked.
- In house: the arrival date is fixed, rooms change through Move Room only, and the departure must stay after the last night already charged.
- Check-in only on the arrival business date, to an assigned, vacant, clean room. The guest's ID and the deposit are required if the settings say so.
- Check-out only when every folio is at zero. Leaving early shortens the stay; leaving on the arrival day still pays one night.
- Folio lines are never edited. Same-day mistakes are voided; audited days get corrections from a manager or night auditor. Direct billing is only for company folios with direct billing allowed, and refunds need a reason.
- Cancellation fees follow the booking's policy at the moment of cancelling. Waiving one needs a manager; tentative bookings cancel free.
- Guests on the do-not-book list cannot be booked.
- Room attendants cannot reassign their rooms, and minibar items can only be charged to a guest who is in house.

## ERPNext integration (optional)

When ERPNext is installed (before or after HotelSuite), extra fields are added on migrate:
- **HotelSuite Settings → Accounting**: Company, Cost Center, Guest Ledger Account and City Ledger Account
- **Charge Code → Income Account**, **Hotel Tax → Tax Account**, **Hotel Payment Method → Account**, **Hotel Company → Customer**

A submitted **Night Audit → Book in Accounts** creates one draft Journal Entry for the business day:

```
Dr Guest Ledger           charges posted that day (tax included) − payments
Cr Income (per charge)    net revenue
Cr Tax (per tax)          tax
Dr Payment method account payments taken
Dr City Ledger (customer) folios settled on a company's account
```

Cancelling or deleting the Journal Entry frees the night audit so it can be booked again. Without ERPNext, none of these fields or buttons exist.

## API

Desk endpoints are in `hotel_suite.api` (they need a logged-in user with the right permission). Guest endpoints are in `hotel_suite.guest_api`.

| Endpoint | Method | Purpose |
|---|---|---|
| `quote` | GET | Nightly prices, totals, packages, rule problems and policy text for a stay |
| `free_rooms` / `room_type_availability` | GET | Rooms free for a stay (ready ones first) / free rooms per type |
| `check_in` / `check_out_summary` / `check_out` | POST | Check in (room, ID details); post due nights and show balances; check out |
| `assign_room` / `move_room` / `rack_move` / `calendar_update` | POST | Room assignment, in-house moves, Room Rack and calendar drags |
| `cancellation_quote` / `cancel_reservation` / `mark_no_show` | GET / POST | Fee preview, cancel with the policy fee, no-show |
| `post_charge` / `add_payment` / `void_transaction` / `post_correction` | POST | Folio postings |
| `transfer_transactions` / `split_transaction` / `new_folio` / `close_folio` / `reopen_folio` | POST | Split billing and settlement |
| `get_room_rack` / `get_front_desk` / `get_housekeeping_board` | GET | Data for the three desk pages |
| `start_task` / `finish_task` / `inspect_task` / `assign_task` / `set_room_status` | POST | Housekeeping |
| `night_audit_preview` / `make_journal_entry` | GET / POST | Pre-audit checks; book an audit in ERPNext |
| `guest_api.search_rooms` | GET (guest) | Free room types and offers for dates and guests |
| `guest_api.book_room` | POST (guest) | Book a room |
| `guest_api.get_booking` / `cancel_booking` / `online_check_in` | GET / POST (guest) | Manage a booking with its token |

Example:

```bash
curl "https://your-site/api/method/hotel_suite.guest_api.search_rooms?property=Main%20Hotel&arrival=2026-12-18&departure=2026-12-21&adults=2&children=1"

curl -X POST https://your-site/api/method/hotel_suite.guest_api.book_room \
  -H "Content-Type: application/json" \
  -d '{"property": "Main Hotel", "room_type": "Deluxe King", "rate_plan": "Best Available Rate",
       "arrival": "2026-12-18", "departure": "2026-12-21", "adults": 2, "children": 1,
       "first_name": "Sara", "last_name": "Khan", "email": "sara@example.com", "phone": "+92 300 1234567"}'
```

## Running tests

```bash
bench --site your-site.local set-config allow_tests true
bench --site your-site.local run-tests --app hotel_suite
```

The suite covers:
- **`tests/test_calculations.py`** (30 tests): season picking, weekend and extra-guest prices, derived plans, packages, quotes with closed nights, inclusive and exclusive taxes without rounding loss, folio totals and tax summaries, charge splitting, routing, city tax, cancellation, no-show and deposit rules, status flows, check-out dates and nights still due, extras, availability and overbooking, occupancy, ADR and RevPAR, audit timing, room readiness, task planning and attendant assignment. These are pure functions, with no database needed.
- **Room Reservation** (9 tests): nightly prices and the first folio, double booking, overselling and the overbooking allowance, occupancy limits, locked statuses, check-in → same-day departure → check-out with invoice and departure clean, unsettled folios, late and early cancellation fees.
- **Guest Folio** (5 tests): locked lines, routing the room to a company folio settled by direct bill, transfer, split and void, closing only at zero, direct bill rules.
- **Night Audit** (4 tests): posting the night and opening the next business day, no-shows with fees, guests due out stopping the audit, one audit per day.
- **Housekeeping Task** (4 tests): planning and floor-based assignment without duplicates, finishing a task with minibar charges, failed then passed inspections, minibar without a guest.

Integration tests build a small hotel of their own inside the test transaction and roll it back after each test.

## Project structure

```
hotel_suite/
├── hotel_suite/
│   ├── hooks.py                    # apps screen, assets, install hooks, row-level permissions, scheduler, JE hooks, jinja
│   ├── install.py                  # roles, property, charge codes, payment methods, channels, policies, rate plans, ERPNext fields
│   ├── api.py                      # desk endpoints: reservations, folios, room rack, front desk, housekeeping, night audit
│   ├── guest_api.py                # guest endpoints: search, book, view, cancel, online check-in (rate limited)
│   ├── tasks.py                    # automatic night audit, hold release, pre-arrival emails, deposit reminders
│   ├── utils/
│   │   ├── calculations.py         # pure maths: prices, packages, taxes, policies, folios, availability, statistics, assignment
│   │   ├── rates.py                # rate plan chains, quotes, stay rules, policy wording
│   │   ├── availability.py         # inventory by room type and room, locks, free rooms
│   │   ├── folios.py               # posting engine: charges, payments, routing, transfers, splits, voids, closing
│   │   ├── front_desk.py           # confirm, assign, check in, move, check out, cancel, no-show, rack moves
│   │   ├── night_audit.py          # posting a night, pre-audit checks, the audit, day statistics
│   │   ├── housekeeping.py         # room status, daily plan, assignment, task progress, minibar, blocks, board
│   │   ├── rack.py                 # Room Rack and Front Desk data
│   │   ├── accounting.py           # optional ERPNext Journal Entry for a night audit
│   │   ├── demo.py                 # Load Sample Data (plays three days through the real flows)
│   │   └── emails.py, guests.py, notify.py, permissions.py, settings.py, dashboard.py, jinja.py
│   ├── hotel_setup/                # settings, property, room types, rooms, charge codes, taxes, payment methods
│   ├── revenue_management/         # rate plans, policies, channels, companies, Booking Channel Analysis
│   ├── front_office/               # guests, reservations, Room Rack + Front Desk pages, calendar, workspace, 3 reports
│   ├── guest_billing/              # folios, night audit, folio + audit print formats, 3 reports
│   ├── housekeeping/               # tasks, attendants, room blocks, lost and found, board, Housekeeping Performance
│   ├── public/                     # desk + web CSS, shared JS (front desk dialogs, status colours, alerts), logo
│   ├── templates/emails/           # confirmation, cancellation, pre-arrival, folio
│   ├── www/                        # /book-a-room, /my-booking
│   └── tests/                      # pure maths tests and test data builders
├── pyproject.toml
└── README.md
```

## Technical highlights

- **A real tape chart in the desk**: an HTML5 drag-and-drop Room Rack built on `frappe.pages`. Drop maths turns a grab position into new dates, and every drop goes through the same server validation as the form.
- **Pricing engine**: seasons with specificity rules, weekend and occupancy-based prices, chained derived plans and package splitting. Each booking keeps its own nightly prices and is only re-priced when its price inputs change.
- **A posting engine with an audit trail**: immutable folio lines, same-day voids against audited corrections, transfers that keep the original business date, and splits that re-split taxes so net plus tax always equals gross.
- **A business-date model** like real hotel systems: the night audit is the only thing that moves the date, it runs in one transaction, and it can run itself after midnight with catch-up.
- **Inventory safety**: availability by room type that understands upgrades and out-of-order rooms, a row lock on the room type while a booking is checked, and overbooking allowed only at the desk.
- **Housekeeping workload balancing** as a tested pure function (credits, floor affinity, limits), plus a live board for supervisors and attendants.
- **Row-level security** for room attendants through permission hooks, and server-side permission checks on every desk action.
- **Guest-facing endpoints** with rate limits, price re-checks, unguessable tokens and only guest-safe fields returned.
- **ERPNext-optional design**: accounting fields are created only when ERPNext is present (also if it arrives later), and the Journal Entry always balances (rounding goes to the guest ledger line).
- **Works on first install**:
  - roles, a property, charge codes, payment methods, channels, policies and rate plans are created on install
  - rate plans price from rack rates until seasons are added
  - one-click sample data that uses the real flows
  - email is optional

## Roadmap

- [ ] Group blocks and allotments (rooms held for a group or tour operator, with a pick-up report)
- [ ] Channel manager connection (rates and availability to online travel agencies)
- [ ] City ledger receipts and statements for companies
- [ ] Guest messaging (SMS / WhatsApp) for pre-arrival and room-ready notices
- [ ] Rate calendar with yield rules (raise prices as occupancy climbs)

## Screenshots

_Add screenshots of the Room Rack with drag-and-drop, the Front Desk page, a guest folio with split billing, the Night Audit checks and report, the Housekeeping Board and the online booking page here._

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, code style and how to run the tests, and use the [issue forms](https://github.com/usama425/HotelSuite/issues/new/choose) to report a bug or request a feature.

Security problems should be reported privately as described in [SECURITY.md](SECURITY.md).

## License

MIT. See [license.txt](license.txt).
