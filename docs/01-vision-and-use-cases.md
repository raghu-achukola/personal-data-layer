# Vision and use cases

## Core thesis
The owner wants to optimize their life. Much of the "waste" comes from lacking
quick, programmatic access to their own information. The data exists, but it's
siloed, unindexed, or only reachable through many single-purpose apps.

The four use cases below are different problems with the **same underlying
technical solution**: one shared ingestion + cataloguing layer, with each
domain as an application on top. The alternative, "123,904 individual apps",
is explicitly what must be avoided.

## 1. Media search for social media content
- Goal: run one or more followings (tech, writing, travel, ...).
- Writing, filming, and talking are not the bottleneck. **Editing/retrieval
  is.** Finding the right clips in hours of footage on a tiny phone screen
  (CapCut etc.) is a major drag on momentum.
- Desired: record raw footage + voice-over, and the prepped raw materials
  appear. Talking about Paris → the clip of the Eiffel Tower is surfaced
  automatically, without scrubbing 1hr+ of footage.
- Desired: "show me all videos of hiking" across the whole library, instead of
  the limited search and scrolling in photo apps today.

## 2. Finances across many accounts
- Many accounts across many banks (necessary). Aggregators only surface a
  single "Total Net Worth" number.
- Questions no current tool answers together:
  - "You pay an annual fee for a premium card. You're losing money unless you use credit X / Y."
  - "Food spending is nearly all dining for 2 months. Your cooking goal is slipping."
  - "Subscription X renews today. You flagged it as waste last month. Cancel?"
  - "Your brokerage account is lagging the index because of uninvested cash. Change?"
  - "You paid for an eligible medical purchase. You should have used card X for rewards
    and submitted a health-account (HSA/FSA) reimbursement."
- Each exists as a separate app. Goal: one integrated system on the same data,
  without sending data to 50 services.
- Goal is **proactive nudges, not dashboards**. Over time the reminders should
  shape spending behavior and build intuition.

## 3. Time and scheduling
- Problem: free time gets wasted because it's unclear what to do, with whom, and when,
  during free time.
- Desired: a packed calendar the owner can "just listen to" and switch off
  their mind, while keeping flexibility to override.
- Broad question: how to schedule the week to maintain friends, hobbies, and
  health.
- Micro questions underneath:
  - What's going on in the city today?
  - What event types haven't I done in a while (book clubs, networking,
    political activism) and should consider this week?
  - Given hard constraints (meetings, doctor appointments), where do grocery
    runs and events fit, including travel time?
  - Bike to event X for exercise in transit, or take transit to save 20 min
    and work out separately?

## Cross-domain: finance × scheduling (key differentiator)
No existing tooling handles the intersection of 2 and 3. A planner might
suggest a $100 make-new-friends event this week, and finance flags it
afterward. The optimal answer may be a $20 equivalent next week. That's only
possible if one planner sees time, money, social goals, and history together,
with **budget as a constraint during planning, not a warning afterward**.
This is the strongest argument for a single shared data layer.

## 4. Language learning
- The owner looks up **context**, not bare definitions/translations, across
  several apps and the web.
- Desired: a local library holding that context, queryable offline (has been
  needed many times without internet).
