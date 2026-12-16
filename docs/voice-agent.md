# Phone voice agent

A caller says "bijli chali gayi" and hears what to do next. Sarvam Voice Agents handles speech and conversation. GridShift on AWS keeps the day's jobs and works out the plan, so the language model never calculates a schedule.

Status: the endpoints are deployed on AWS and tested live over HTTP. They are not connected to a Sarvam agent yet, so no voice call has been tested.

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
- Caller says the power is gone: use power_cut straight away. Send expected_minutes only if the caller gave a time. If they do not know, leave it blank and tell them the return time is a guess.
- Caller learns when power will return: use power_cut again with the new number of minutes from now.
- Power has returned: use power_back.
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
| `power_cut` | `power-cut` | `expected_minutes` (number, or blank if unknown) | Power went out, or the expected return time changed |
| `power_back` | `power-back` | none | Power returned |
| `get_plan` | `plan` | none | The caller asks what to do |
| `job_status` | `job-status` | `title`, `done` (true or false) | A job finished, or was wrongly assumed finished |

`jobs` is a list, or the same list as JSON text:

```json
[
  {"title": "Stitch blouses", "minutes": 90, "needs_power": true, "due": "18:00", "worker": "Asha", "machine": "sewing machine", "after": ["Cut cloth"]},
  {"title": "Cut cloth", "minutes": 45, "needs_power": false, "due": "16:00", "worker": "Asha"}
]
```

`due` is 24-hour time in IST. `worker`, `machine` and `after` are optional.

Tell the agent to say "ek minute, plan dekh rahi hoon" before a tool call. The first call after a quiet period takes a few seconds longer while Lambda starts.

## Evening-before call

GridShift can phone the shop the evening before an announced cut. It looks for tomorrow's cut in the configured area, plans the sample bakery day around it and speaks a fixed Hindi message: when the power will be off, what to finish first and what could be late. No matching cut means no call. Every time comes from the notice or the solver.

Status: built and tested with Sarvam mocked. It is not deployed and no call has been placed.

### Try it without calling

`POST /api/voice/call-ahead` with the same bearer token and the body `{"dry_run": true}`. A dry run is also the default. It returns the message in Hindi and English, the plan, how fresh the notice is, and `settings_needed`, the names of any settings still missing or malformed.

`{"dry_run": false}` places one real call. The request cannot choose a number: extra fields are refused.

### Settings

Create these in Systems Manager Parameter Store, in the same region as the stack. Keep the default `aws/ssm` key for the SecureString ones, because the function has no access to other keys.

| Name | Type | Value |
|---|---|---|
| `/gridshift/calls/api-key` | SecureString | Sarvam workspace API key |
| `/gridshift/calls/recipient-number` | SecureString | The only number ever called, with country code, such as `+91` and 10 digits |
| `/gridshift/calls/agent-phone-number` | SecureString | The Sarvam number that calls out, with country code |
| `/gridshift/calls/org-id` | String | Sarvam organisation ID |
| `/gridshift/calls/workspace-id` | String | Sarvam workspace ID |
| `/gridshift/calls/app-id` | String | Sarvam agent ID |
| `/gridshift/calls/app-version` | String | Committed agent version, a whole number |
| `/gridshift/calls/connection-id` | String | Sarvam phone connection ID |

Run this in PowerShell 7. It asks for each value, hides the secret ones and keeps them out of the command history:

```powershell
$region = 'ap-south-1'
$settings = [ordered]@{
  'api-key' = 'SecureString'; 'recipient-number' = 'SecureString'; 'agent-phone-number' = 'SecureString'
  'org-id' = 'String'; 'workspace-id' = 'String'; 'app-id' = 'String'; 'app-version' = 'String'; 'connection-id' = 'String'
}
foreach ($name in $settings.Keys) {
  $type = $settings[$name]
  $value = if ($type -eq 'SecureString') { Read-Host $name -MaskInput } else { Read-Host $name }
  aws ssm put-parameter --region $region --name "/gridshift/calls/$name" --type $type --overwrite "--value=$($value.Trim())" --query Version
}
Remove-Variable value
```

Only call a number whose owner has agreed to it. Sarvam's phone provider may refuse numbers on the do-not-disturb register.

### Sarvam agent

Add these input variables to the agent, each with an empty default: `call_type`, `call_message`, `power_off`, `tomorrow_plan`, `jobs_at_risk`. Then add this to its instructions, commit a new version and store that number as `app-version`:

```text
If call_type is "evening_before", you called the shop about an announced power cut tomorrow.
- You have already spoken call_message. Repeat or explain it if asked, in simple Hindi.
- Answer only from call_message, power_off, tomorrow_plan and jobs_at_risk. Do not use any tool on this call.
- Never add a time that is not in them. If you do not know, say so.
- If the person says it is a wrong number or asks you to stop, apologise and end the call.
```

### The 7 PM schedule

Off by default. Deploy with the stack parameter `EveningCallSchedule=ENABLED` to turn it on, and `CallArea` to change the area from `Sector 20, Rohini`.

### Safeguards

- At most one real call every 2 minutes, enforced by a conditional write in DynamoDB before dialling. A failed call still uses the slot, because Sarvam may have dialled.
- No automatic retries, from GridShift, EventBridge or Lambda.
- The API key, phone numbers and Sarvam's replies are never logged or returned.
- Tomorrow's plan is saved as `demo-shop-tomorrow`, so it never replaces today's `demo-shop` plan. It starts at 8 AM on the day of the cut, so do not use it with `get_plan` before then.

## Access

Deploy with the `VoiceToolToken` parameter set to a long random value, then enter the same value as a bearer token in Sarvam's secrets screen. Never commit it. If the parameter is empty, the voice endpoints return 503.

## Limits

- One shared demo plan. Real use needs a separate plan and identity check for each shop.
- The plan assumes the last schedule was followed. It names any job it assumes is finished so the caller can correct it.
- If the caller does not know when power will return, the plan starts from 46 minutes, the median unplanned outage in the 2024-25 Delhi utility reports. That is not a forecast for any location.
- It plans up to about a day ahead and does not know shop closing times.
- Saved plans expire after 48 hours. Phone numbers are not stored by GridShift. Sarvam keeps its own call records.
