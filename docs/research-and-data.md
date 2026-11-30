# Research and data notes

## Prior art and scheduling model

- **OpenOutages** is an India-focused, crowdsourced outage reporting and monitoring project. Its repository describes planned DISCOM notices alongside crowd reports. GridShift uses that monitoring category as context; its product job is dispatching a household's own dependent tasks around scarce electricity.
- **ESMI / WatchYourPower (Prayas Energy Group)** publishes minute-wise voltage readings from Indian monitors. Its data notes define zero voltage as an outage and missing readings as unavailable data. They state the public series covers Nov 2014–Dec 2018, with non-continuous locations and discontinued monitors. The Harvard Dataverse record lists location metadata and 2014–2019 voltage files. Downloads currently return a required guestbook gate. Because the actual tabular contents were not inspectable without submitting a response, no guessed schema or readings are integrated. GridShift exposes this limitation instead of presenting ESMI as already loaded.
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

ESMI source facts were checked against [WatchYourPower's minute-wise data notes](https://watchyourpower.org/minute_wise_data.php), the [public data-download page](https://watchyourpower.org/download_raw_data.php), and the [Harvard Dataverse record](https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/CLLZZM). The page says missing records mean unavailable data, not outage; [Dataverse download attempts](https://dataverse.harvard.edu/api/access/datafile/3360848) returned a required guestbook response. The WatchYourPower site says its displayed data can be downloaded for up to 100 days, but on 30 Nov 2026 its public form returned “No data found” for the listed Aundh-Pune location on 1–7 Nov 2026, and the spreadsheet link on its [ESMI Expanse page](https://watchyourpower.org/esmi_expanse.php) returned 404. This does not prove all date ranges or locations are unavailable; it means no actual rows were obtained for inspection through that route. Actual ESMI columns, units, time-zone format, and row-level quality could not be checked, so ESMI import is not enabled in this MVP.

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
