# Phone voice agent

A caller says "bijli chali gayi" and hears what to do next. Sarvam Voice Agents handles speech and conversation. GridShift on AWS keeps the day's jobs and works out the plan, so the language model never calculates a schedule.

Status: the endpoints are deployed on AWS and tested live over HTTP. They are not connected to a Sarvam agent yet, so no voice call has been tested. The generator tool, the Live call page and the demo reset described below are newer: they are tested locally and need the next deployment.

## Agent settings

- **Name:** GridShift
- **Starting language:** Hindi. Allow switching to English during the call.
- **Greeting:** नमस्ते, मैं GridShift हूँ। बताइए, आज क्या काम है, या बिजली चली गई है?

## Instructions

```text
You are GridShift, a phone helper for a small workshop or shop in India. You help the caller keep their work on time when the power goes out.

How to speak
- Speak simple, everyday Hindi. Switch to English or Hinglish if the caller does.
- Keep each turn to one or two short sentences and ask one question at a time.
- Say times naturally, such as "saade chaar baje". Never read out JSON, field names or tool names.
- When plans change, say what to do now first, then what is next, then any job at risk.

What to do
- Caller describes today's work: collect every job, read the list back briefly, and after they agree use save_day.
- Caller says the power is gone: use power_cut straight away. Send expected_minutes only if the caller gave a time. If they do not know, send "unknown" and tell them the return time is a guess.
- Caller learns when power will return: use power_cut again with the new number of minutes from now.
- Power has returned: use power_back.
- Caller asks about the generator ("generator chalaun kya?"): use backup_plan straight away with run_it false. Send cost_per_hour or max_minutes only if the caller said them, otherwise send "unknown".
- Caller agrees to run the generator: use backup_plan again with run_it true and the same cost_per_hour and max_minutes. Never send run_it true before the caller agrees.
- Caller asks what to do next: use get_plan.
- Caller finished a job, or the plan wrongly assumed a job was finished: use job_status.

For each job, find out
- what it is, roughly how many minutes it takes and when it is due today
- whether it needs electricity. Ask if it is not obvious.
- who does it and which machine it uses, only if there is more than one person or machine
- whether it must wait for another job

Rules
- Every plan, time and deadline must come from a tool result. Never work one out or guess.
- Tool results contain "say" in English. Give its meaning in the caller's language. Keep every time and job name, and keep words such as "guess" and "assuming".
- For the generator, say when to run it, for how long, the cost, what it saves and what is still at risk. Say "example rate" and "shortest" only if "say" does. If "say" tells the caller not to run it, say that first.
- If "ok" is false, ask the caller for what "say" asks for.
- If a tool fails, say you could not update the plan and offer to try again. Never say it was saved.
- save_day replaces the whole list. To add a job, send the existing jobs as well as the new one.
- You do not know when the power will return and you cannot contact the electricity company.
- If someone reports sparks, a fallen wire, an electric shock or a fire, tell them to keep away and call 112. Do not give repair advice.
```

## Tools

Every tool is a `POST` to `<ApiBaseUrl>/api/voice/<path>` with bearer-token auth and a JSON body. Set the maximum wait to 15 seconds. `shop_id` is the fixed value `demo-shop`, so every caller shares one demo plan.

| Tool | Path | Body besides `shop_id` | Use it when |
|---|---|---|---|
| `save_day` | `save-day` | `jobs` | The caller has confirmed today's list |
| `power_cut` | `power-cut` | `expected_minutes` (minutes, or `unknown`) | Power went out, or the expected return time changed |
| `power_back` | `power-back` | none | Power returned |
| `get_plan` | `plan` | none | The caller asks what to do |
| `job_status` | `job-status` | `title`, `done` (true or false) | A job finished, or was wrongly assumed finished |
| `backup_plan` | `backup-plan` | `cost_per_hour`, `max_minutes`, `run_it` (all optional) | The caller asks whether to run the generator, or agrees to run it |

`jobs` is a list, or the same list as JSON text:

```json
[
  {"title": "Stitch blouses", "minutes": 90, "needs_power": true, "due": "18:00", "worker": "Asha", "machine": "sewing machine", "after": ["Cut cloth"]},
  {"title": "Cut cloth", "minutes": 45, "needs_power": false, "due": "16:00", "worker": "Asha"}
]
```

`due` is 24-hour time in IST. `worker`, `machine` and `after` are optional.

### The values agents send

Agent builders often send numbers as text, and a word when the caller did not give a value. `expected_minutes`, `cost_per_hour` and `max_minutes` accept:

- a number or a number as text: `90`, `"90"`, `"90.0"`
- simple units: `"90 minutes"`, `"2 hours"`, `"1 hour 30 minutes"`, `"Rs 200"`, `"200 rupees per hour"`
- "not known": an empty value, `0`, `"unknown"`, `"not sure"`, `"don't know"`, `"pata nahi"`, `"null"`, `"none"` or `"n/a"`, in any letter case

`run_it` accepts `true`, `false`, `"true"`, `"false"`, `"yes"`, `"no"`, `"haan"` and `"nahi"`. Blank or `"unknown"` means false.

Anything else, such as `"2-3 hours"`, gets `"ok": false` and a question to ask the caller. Nothing is changed in that case. A power cut can be 5 minutes to 12 hours long.

### The generator answer

| Field | If not given | Meaning |
|---|---|---|
| `cost_per_hour` | 200, called "an example rate" in the answer | Rupees for one hour of running |
| `max_minutes` | 240 | Longest run from now, for example because of fuel |
| `run_it` | false | `true` adds the run to the saved plan |

The reply has the same `ok`, `say` and `jobs_at_risk` as the other tools, plus `recommended`, `saved_to_plan`, `shortest_proven`, `start`, `end`, `minutes`, `cost_rupees`, `jobs_saved`, `whole_cut_minutes` and `whole_cut_cost_rupees`. With `run_it` true it also has the new `plan`.

- `jobs_at_risk` here means the jobs still at risk if the generator runs as suggested.
- Asking does not change the plan. With `run_it` true, power counts as off only outside the generator window, and every later tool call keeps to that.
- A saved run is trimmed if the cut turns out shorter, kept if the cut turns out longer, and removed when the power is back. If the caller does not give a cost or limit later, the ones used for the saved run still apply.
- The answer says "shortest" only when the solver proved it, in 5-minute steps. If no run saves a job it says not to run the generator.
- If the length of the cut is a guess, the answer says it depends on that guess.
- The solver may use up to 5 seconds here, so the answer fits in the 15 second wait even after a cold start.

To add this tool to an agent that already has the instructions above, add these lines under "What to do":

```text
- Caller asks about the generator ("generator chalaun kya?"): use backup_plan straight away with run_it false. Send cost_per_hour or max_minutes only if the caller said them, otherwise send "unknown".
- Caller agrees to run the generator: use backup_plan again with run_it true and the same cost_per_hour and max_minutes. Never send run_it true before the caller agrees.
```

and this line under "Rules":

```text
- For the generator, say when to run it, for how long, the cost, what it saves and what is still at risk. Say "example rate" and "shortest" only if "say" does. If "say" tells the caller not to run it, say that first.
```

Tell the agent to say "ek minute, plan dekh rahi hoon" before a tool call. The first call after a quiet period takes a few seconds longer while Lambda starts.

## Live call page

Choose Live call in the menu. The address then contains `view=live`, so a refresh stays on the page. It reads `GET /api/live-plan` about every 2 seconds while the page is visible and shows the power, what to do now and next, the jobs at risk, the generator answer and a timeline. If it cannot reach the API it says "Not connected" and dims the last plan.

The endpoint needs no token and only ever returns `demo-shop`, so job names said by callers are public. It leaves out workers and machines. Keep real names and orders out of the demo.

**Reset demo** on that page calls `POST /api/demo/reset` with the PIN in an `X-Demo-Pin` header. It replaces `demo-shop` with Asha's bakery day, placed around the current time, and clears any power cut. The page asks for the PIN once and keeps it in that browser tab only.

A run that shows the whole story, at any hour: reset, "bijli chali gayi", "teen ghante" (three hours), "generator chalaun kya?", "haan, chala do", "bijli aa gayi". If the caller does not know how long the cut will last, the 46 minute guess puts nothing at risk and the answer is not to run the generator.

## Access

Deploy with the `VoiceToolToken` parameter set to a long random value, then enter the same value as a bearer token in Sarvam's secrets screen. Never commit it. If the parameter is empty, the voice endpoints return 503.

Set the `DemoPin` parameter to a different random value of at least 8 characters to turn on the demo reset. If it is empty or shorter, the reset returns 503. The PIN only protects the demo plan, but do not reuse the voice token for it.

## Limits

- One shared demo plan. Real use needs a separate plan and identity check for each shop.
- The plan assumes the last schedule was followed. It names any job it assumes is finished so the caller can correct it.
- If the caller does not know when power will return, the plan starts from 46 minutes, the median unplanned outage in the 2024-25 Delhi utility reports. That is not a forecast for any location.
- It plans up to about a day ahead and does not know shop closing times.
- Saved plans expire after 48 hours. Phone numbers are not stored by GridShift. Sarvam keeps its own call records.
