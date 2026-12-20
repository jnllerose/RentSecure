#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 18pt, weight: "bold")[RentSecure — System Usability Scale (SUS) Evaluation Kit]
]
#align(center)[
  *Purpose:* measure perceived usability of the RentSecure mobile app \
  *Target:* mean SUS ≥ 68 from n = 24 testers (capstone criterion)
]
#v(1em)

== 1. Overview

The System Usability Scale (Brooke, 1996) is a 10-item questionnaire that yields a single 0–100 usability score. RentSecure targets a mean SUS of at least 68, the widely cited "above average" threshold.

*Test environment:* each tester uses their own Android phone (or a provided device) running the RentSecure Expo app, with the Raspberry Pi device and backend available. No coaching is given beyond a one-minute product overview.

== 2. The 10-item SUS questionnaire

For each statement, the tester marks one response on a 5-point scale (1 = strongly disagree, 5 = strongly agree).

#table(
  columns: (3.2fr, 1fr, 1fr, 1fr, 1fr, 1fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Statement*], [*1*], [*2*], [*3*], [*4*], [*5*],
  [1. I think that I would like to use this system frequently.], [], [], [], [], [],
  [2. I found the system unnecessarily complex.], [], [], [], [], [],
  [3. I thought the system was easy to use.], [], [], [], [], [],
  [4. I think that I would need the support of a technical person to be able to use this system.], [], [], [], [], [],
  [5. I found the various functions in this system were well integrated.], [], [], [], [], [],
  [6. I thought there was too much inconsistency in this system.], [], [], [], [], [],
  [7. I would imagine that most people would learn to use this system very quickly.], [], [], [], [], [],
  [8. I found the system very cumbersome to use.], [], [], [], [], [],
  [9. I felt very confident using the system.], [], [], [], [], [],
  [10. I needed to learn a lot of things before I could get going with this system.], [], [], [], [], [],
)

== 3. Scoring

Each item is rated 1 to 5. For a single tester:

#v(0.3em)
```text
SUS = 2.5 × (
        (Q1-1) + (Q3-1) + (Q5-1) + (Q7-1) + (Q9-1)     // odd items
      + (5-Q2) + (5-Q4) + (5-Q6) + (5-Q8) + (5-Q10)    // even items
      )
```
#v(0.3em)

Equivalently: *odd* items contribute `rating - 1`, *even* items contribute `5 - rating`, and the total is the sum of all ten contributions multiplied by 2.5, giving 0–100.

*Interpretation (published benchmarks):* 68 = "OK" (average), 72 = "good", 85 = "excellent". A mean ≥ 68 across 24 testers meets the project target.

== 4. Evaluation protocol

*Pre-test (1 minute):*
+ Introduce RentSecure as a portable room-security device for renters.
+ Do *not* explain how to use the app; ask the tester to complete the tasks unaided.

*Tasks (observe, do not assist):*
1. Register an account and sign in.
2. Bind the Raspberry Pi device (enter device ID + secret).
3. Set the security mode to *Away*.
4. Add an emergency contact.
5. View the event history and identify an event.
6. Enroll your face using the on-device training flow.
7. (Optional) Remove / transfer the device.

For each task, record: completion (yes/no), time on task, and any observed errors or confusion.

*Post-test:*
+ Administer the 10-item SUS questionnaire (Section 2).
+ Record one optional free-text comment per tester.

== 5. Scoring sheet

#table(
  columns: (1.2fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1.3fr),
  stroke: 0.6pt,
  inset: 4pt,
  [*Tester*], [*Q1*], [*Q2*], [*Q3*], [*Q4*], [*Q5*], [*Q6*], [*Q7*], [*Q8*], [*Q9*], [*Q10*], [*SUS*],
  [1], [], [], [], [], [], [], [], [], [], [], [],
  [2], [], [], [], [], [], [], [], [], [], [], [],
  [3], [], [], [], [], [], [], [], [], [], [], [],
  [4], [], [], [], [], [], [], [], [], [], [], [],
  [5], [], [], [], [], [], [], [], [], [], [], [],
  [6], [], [], [], [], [], [], [], [], [], [], [],
  [7], [], [], [], [], [], [], [], [], [], [], [],
  [8], [], [], [], [], [], [], [], [], [], [], [],
  [9], [], [], [], [], [], [], [], [], [], [], [],
  [10], [], [], [], [], [], [], [], [], [], [], [],
  [11], [], [], [], [], [], [], [], [], [], [], [],
  [12], [], [], [], [], [], [], [], [], [], [], [],
  [13], [], [], [], [], [], [], [], [], [], [], [],
  [14], [], [], [], [], [], [], [], [], [], [], [],
  [15], [], [], [], [], [], [], [], [], [], [], [],
  [16], [], [], [], [], [], [], [], [], [], [], [],
  [17], [], [], [], [], [], [], [], [], [], [], [],
  [18], [], [], [], [], [], [], [], [], [], [], [],
  [19], [], [], [], [], [], [], [], [], [], [], [],
  [20], [], [], [], [], [], [], [], [], [], [], [],
  [21], [], [], [], [], [], [], [], [], [], [], [],
  [22], [], [], [], [], [], [], [], [], [], [], [],
  [23], [], [], [], [], [], [], [], [], [], [], [],
  [24], [], [], [], [], [], [], [], [], [], [], [],
  [*Mean*], [], [], [], [], [], [], [], [], [], [], [],
)

== 6. Reporting

Report the mean SUS across all testers, plus:
+ Per-item mean (to identify the weakest aspects of the app).
+ Median and standard deviation.
+ Task completion rate and error count per task (from Section 4).
