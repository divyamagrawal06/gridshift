# Research and data notes

## Prior art and scheduling model

- **OpenOutages** is an India-focused, crowdsourced outage reporting and monitoring project. Its repository describes planned DISCOM notices alongside crowd reports. GridShift uses that monitoring category as context; its product job is dispatching a household's own dependent tasks around scarce electricity.
- **ESMI / WatchYourPower (Prayas Energy Group)** publishes minute-wise voltage readings from Indian monitors. Its data notes define the source's no-supply threshold as voltage at or below 130 V and missing readings as unavailable data. The Harvard Dataverse bulk files remain behind a required guestbook gate, but the public WatchYourPower report page exposes its actual minute series for a selected 31-day period. GridShift integrates one inspected report for Aundh, Pune, Maharashtra (1–31 March 2018), not the gated bulk files. This report is one historic site sample and is never treated as current supply or a forecast.
- **TrustBridge Foundation, AnalysingPowerOutage_Delhi_2024-25** publishes cleaned report CSVs for BRPL, BYPL and TPDDL. The repository describes conversion of DISCOM outage PDFs into CSV and notes that structures vary by utility. These data are shown as historical utility reports, not realized real-time events or forecasts.
- **Resource-constrained project scheduling (RCPSP)** is the closest operations-research formulation: precedence constraints plus limited renewable resources, extended here with deadlines, optional electricity requirements and outage windows. The CP-SAT model uses optional interval variables, precedence constraints, `NoOverlap` on shared resources, and a weighted completion / lateness / power-exposure objective. Google OR-Tools' job-shop guide documents the same interval, precedence and resource-exclusivity primitives. A recent survey reviews how RCPSP extensions handle additional resource and uncertainty constraints.
- **Checkpointing** is an execution policy, not an optimized stochastic checkpoint interval. GridShift saves work in user-selected checkpoint chunks and replays only work after the last completed checkpoint following a simulated interruption.

## Dataset inspection before integration

Accessed 30 Nov 2026 from source revision `7426fddbd9aaa0973b538f77dbce025fbdf29871`. The three TrustBridge CSVs were downloaded from the public repository and read as UTF-8 CSVs. Rebuild the aggregate with `bash scripts/download_trustbridge_data.sh`; the raw files stay under the ignored `data/source-download/` folder. Exact observed headers were:

| Utility | Rows | Header fields used | Observed date coverage | Validation |
| --- | ---: | --- | --- | --- |
| BRPL | 18,168 | `Date`, `Outage_Start_Time`, `Outage_End_Time`, `Duration_minutes`, `Reason_for_Outage`, `Grid_Name`, `Feeder_Name`, `Affected_Area` | 1 Apr 2024–31 Mar 2025 | All date/time rows parsed; 0 duration disagreements >1 minute; 2 zero-length (00:00 duration) records flagged |
| BYPL | 3,866 | `Date`, `Start_Time`, `End_Time`, `Duration_minutes`, `Main_Reason`, `Division`, `SubDivision`, `Main Area affected` | 1 Apr 2024–27 Mar 2025 | All date/time rows parsed; 0 duration disagreements >1 minute; 0 zero-length records |
| TPDDL | 10,663 | `Date`, `From_Time`, `To_Time`, `Duration_minutes`, `From_Date`, `To_Date`, `Zone`, `Area_Affected`, `Reason` | 1 Apr 2024–31 Aug 2024 | All date/time rows parsed; 0 duration disagreements >1 minute; 0 zero-length records |

The app bundles only a derived aggregate: counts and source-reported duration by DISCOM/month, and report counts by reported start hour. It does not bundle the raw CSVs. The source repository has no clear license file at its root; the build keeps the source link and attribution visible and leaves raw downloads with the source publisher. The public source landing page is [TrustBridge's repository](https://github.com/TrustBridge-Foundation/AnalysingPowerOutage_Delhi_2024-25).

The per-DISCOM coverage is incomplete and non-comparable. In particular, TPDDL's supplied file ends in Aug 2024; the combined view must not be read as full-year coverage or as an outage probability denominator. A count of reports is not a measure of observed outage duration at a household. The chart normalizes each hour by the highest reported count for visual scale only and labels it as historical context.

ESMI's minute-wise semantics and [data-use terms](https://watchyourpower.org/terms_of_data_use.php) were checked against the official [data notes](https://watchyourpower.org/minute_wise_data.php), [report page](https://watchyourpower.org/reports.php?category_id=3&state=Maharashtra&district=Pune&location_id=130&from_date=01%2F03%2F2018&to_date=31%2F03%2F2018), and [Harvard Dataverse record](https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/CLLZZM). Dataverse's bulk file route returned a guestbook gate, the live form returned “No data found” for Aundh-Pune on 1–7 Nov 2026, and the ESMI Expanse XLSX link returned 404. However, the official report route returned the actual minute series for March 2018. GridShift checked all 44,640 timestamps: they span 1 Mar 00:00 through 31 Mar 23:59 at one-minute intervals with no gaps or duplicates. Source categories sum to 43,233 normal, 0 low, 0 high, 27 no-supply and 1,380 no-data minutes. The report's voltage series independently contains exactly 27 readings at or below 130 V, all from 16 Mar 13:22 through 13:48; this is displayed as one 27-minute historical event ending at 13:49. No-data timestamps could not be safely localized from the returned chart data, so the product leaves those 1,380 minutes unknown and does not distribute them across hours. The report omits timezone offset; GridShift preserves local wall-clock values and makes no conversion. The derived summary is generated by `scripts/build_esmi_summary.py`, and its source report link, retrieval timestamp, validation flags and definitions are bundled in `data/esmi-summary.json`. The official terms allow non-commercial/academic/research use with attribution; the product is a non-commercial hackathon prototype and the source is attributed in-app.

## Announced cuts

[Tata Power-DDL's scheduled outage page](https://www.tatapower-ddl.com/scheduleoutage/119/customers/outage-details/scheduled-outage) lists planned maintenance cuts for North and North-West Delhi as one HTML table. Its `robots.txt` allowed the path when checked on 16 Dec 2026. That evening it listed 27 cuts for 18 December, and all 27 rows were read.

- A schedule reads the page hourly. Visitors only read the saved list. If a read fails or the table changes, the last good list stays, marked as a saved copy with its time. `backend/app/cuts-snapshot.json` is the final fallback; refresh it from `backend/` with `python -m app.notices`.
- The page shows one day at a time, so GridShift keeps each day it has read until that day is over.
- Durations are worked out from the start and end times, because the page's own duration column is sometimes wrong. Rows with missing or unbelievable values are skipped and counted.
- These are announcements from one utility. They are not a forecast, not a record of what happened and not all of Delhi. They do not feed the historical charts or the evaluation.
- Consumer counts are the utility's own. The heatmap adds them up per district and hour, so one consumer can be counted more than once.

## Leakage and evaluation

The evaluation dashboard uses a user-visible deterministic simulation input. The four policies receive the same tasks and event list. The policy schedule is made before the simulator reveals a scenario event; the event then affects task completion, lost work and idle time at its simulated start. The demo event is a user-triggered scenario, not a dataset-derived outage or an estimate of real household outcomes. Historical summary counts do not feed the demo simulation and no post-decision historical rows are used to claim predictive accuracy.

## Sources

- [OR-Tools job-shop scheduling guide](https://developers.google.com/optimization/scheduling/job_shop)
- Hartmann & Briskorn (2022), [An updated survey of variants and extensions of RCPSP](https://doi.org/10.1016/j.ejor.2021.05.004)
- Sánchez et al. (2023), [Resource-constrained multi-project scheduling problem: A survey](https://doi.org/10.1016/j.ejor.2022.09.033)
- [OpenOutages repository](https://github.com/areebahmeddd/OpenOutages)
- [TrustBridge Delhi outage data repository](https://github.com/TrustBridge-Foundation/AnalysingPowerOutage_Delhi_2024-25)
- [ESMI minute-wise data notes](https://watchyourpower.org/minute_wise_data.php)
- [ESMI Harvard Dataverse record](https://doi.org/10.7910/DVN/CLLZZM)
