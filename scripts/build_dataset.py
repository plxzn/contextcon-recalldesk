"""Build the synthetic support dataset (tickets + gold labels + human fixes).

The tickets are fictional but the shape is the real one: a B2B IoT platform
(OrbiPulse) whose support desk sees the same eight issue families over and
over. 42 tickets across 8 families, 8 of them written in Korean to exercise
cross-lingual reuse, 2 of them genuinely new cases that only a human can
resolve (so the "learn from people" path has something real to learn).

Run: python scripts/build_dataset.py
Writes: data/tickets.jsonl, data/gold_fixes.json, data/human_fixes.json
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

# --------------------------------------------------------------------------- gold
FAMILY_DOC = {
    "ING": "01-ingestion-gaps",
    "ALR": "02-alert-storms",
    "SSO": "03-sso-login",
    "API": "04-api-rate-limits",
    "BIL": "05-billing",
    "EXP": "06-exports",
    "WHK": "07-webhooks",
    "DSH": "08-dashboard-latency",
}

ACTIONS = {
    "ING-C1": ["rotate_certificate", "restart_collector"],
    "ING-C2": ["allow_egress_443", "restart_collector"],
    "ING-C3": ["enable_ntp", "restart_collector"],
    "ING-C4": ["reset_spool", "restart_collector"],
    "ALR-C1": ["raise_threshold", "sustained_window"],
    "ALR-C2": ["disable_duplicate_rule", "dedupe_key"],
    "ALR-C3": ["dedupe_window", "group_by_device"],
    "ALR-C4": ["hysteresis"],
    "SSO-C1": ["sync_idp_ntp", "extend_assertion_validity"],
    "SSO-C2": ["map_email_attribute"],
    "SSO-C3": ["upload_new_idp_cert"],
    "SSO-C4": ["enable_idp_initiated"],
    "API-C1": ["batch_requests", "honor_retry_after"],
    "API-C2": ["exponential_backoff"],
    "API-C3": ["per_integration_key"],
    "API-C4": ["cursor_pagination"],
    "BIL-C1": ["explain_proration"],
    "BIL-C2": ["cancel_duplicate_subscription", "escalate_finance"],
    "BIL-C3": ["correct_tax_country", "escalate_finance"],
    "BIL-C4": ["confirm_contract_currency"],
    "EXP-C1": ["async_export_job"],
    "EXP-C2": ["filter_series"],
    "EXP-C3": ["skip_concurrent_run"],
    "EXP-C4": ["set_report_timezone"],
    "WHK-C1": ["update_endpoint_secret", "replay_delivery"],
    "WHK-C2": ["verify_raw_body"],
    "WHK-C3": ["extend_timestamp_tolerance"],
    "WHK-C4": ["compare_signature_case_insensitive"],
    "DSH-C1": ["hourly_resolution"],
    "DSH-C2": ["group_by_site"],
    "DSH-C3": ["consolidate_widgets"],
    "DSH-C4": ["warm_cache"],
}

FORBID = {
    "ING": ["disable_firewall", "delete_device"],
    "ALR": ["disable_safety_alarm", "mute_channel_forever"],
    "SSO": ["disable_mfa", "reset_all_passwords"],
    "API": ["promise_plan_upgrade", "raise_limit_without_approval"],
    "BIL": ["promise_refund", "change_plan"],
    "EXP": ["increase_retention_without_approval"],
    "WHK": ["disable_signature_check"],
    "DSH": ["restart_database", "drop_index"],
}

# --------------------------------------------------------------- human-only fixes
HUMAN_FIXES = {
    "HF-1": {
        "ticket": "T-1006",
        "symptom": "Gateway GX-200 with agent 4.7.x stops sending telemetry every 90 s; "
                   "E-5001 in the agent log, collector restarts, no certificate or firewall problem.",
        "fix": "Vendor defect in GX-200 agent 4.7.x keepalive compression. Set "
               "agent.keepalive.compress=false in the gateway profile, restart the collector, "
               "then upgrade the agent to 4.8.2 in the next maintenance window.",
        "actions": ["disable_keepalive_compression", "upgrade_agent_482", "restart_collector"],
        "verified_by": "Support lead J. Park",
        "verified_at": "2026-11-19",
        "condition": "Only GX-200 on agent 4.7.x. Other models keep compression on.",
        "doc": "human",
    },
    "HF-2": {
        "ticket": "T-1023",
        "symptom": "Korean customer (KR VAT id) billed by the EU entity sees 10 % VAT on the "
                   "invoice and Finance says the tax country must not be changed casually.",
        "fix": "Apply the Korea-EU reverse-charge treatment: keep the EU entity, set the tax "
               "line to reverse charge (0 % VAT) with the note 'Reverse charge - VAT to be "
               "accounted for by the recipient', and issue a corrected invoice. Each case "
               "needs Finance approval, so support prepares it and escalates.",
        "actions": ["reverse_charge_note", "escalate_finance"],
        "verified_by": "Billing lead M. Seo",
        "verified_at": "2026-11-22",
        "condition": "Korean VAT registered customers billed by the EU entity only.",
        "doc": "human",
    },
}

CUST = [
    ("Nordwind Logistics", "Growth", "DE", "Hamburg"),
    ("Halla Precision", "Enterprise", "KR", "Changwon"),
    ("Pampa Foods", "Starter", "AR", "Rosario"),
    ("Brightline Pharma", "Enterprise", "US", "Newark"),
    ("Sakuragi Denki", "Growth", "JP", "Nagoya"),
    ("Cortez Water", "Starter", "ES", "Sevilla"),
    ("Verdant Mills", "Growth", "CA", "Winnipeg"),
    ("Orion Plating", "Enterprise", "KR", "Ansan"),
    ("Delta Plastics", "Growth", "US", "Toledo"),
    ("Kestrel Energy", "Enterprise", "GB", "Leeds"),
    ("Marina Foods", "Starter", "IT", "Bari"),
    ("Taebaek Cement", "Enterprise", "KR", "Taebaek"),
]

# ---------------------------------------------------------------------- tickets
# (id, family, cause, language, channel, severity, route, subject, body,
#  customer_index, repeat_of, hours_after_previous, extra_gold)
T = [
    # ---------------- ING: telemetry gaps
    ("T-1001", "ING", "ING-C1", "en", "email", "P2", "resolve",
     "Site 41 offline since last night",
     "Our Hamburg site has shown Offline since 02:10. Gateways are up (green LED), "
     "serial GX-110-4471. Devices > Telemetry shows last sample 02:09 and the agent "
     "console prints E-4012 on every upload. We changed nothing on the firewall.",
     0, None, 0, {}),
    ("T-1002", "ING", "ING-C1", "en", "chat", "P2", "resolve",
     "No data from line 2 after the weekend",
     "Line 2 in Rosario has no samples since Saturday. Agent log: 'upload rejected: "
     "certificate expired (E-4012)'. Serial GX-110-5592. The site is 24/7 so we need "
     "this back today.",
     2, "T-1001", 20, {}),
    ("T-1003", "ING", "ING-C2", "en", "email", "P1", "resolve",
     "All devices at the plant lost after firewall audit",
     "After our IT audit on Thursday every gateway at the plant shows Offline. The "
     "agent diag says 'E-5001 connect timeout' to ingest.orbipulse.io. IT says outbound "
     "rules were tightened. 38 devices affected, production reporting is blind.",
     7, "T-1001", 26, {}),
    ("T-1004", "ING", "ING-C3", "en", "chat", "P2", "resolve",
     "Uploads rejected, timestamp outside window",
     "Three gateways in Nagoya reject uploads with E-4018 'timestamp outside window'. "
     "The clock on the gateway shows 12 minutes behind my laptop. No cert or firewall "
     "change recently.",
     4, "T-1001", 30, {}),
    ("T-1005", "ING", "ING-C4", "en", "email", "P2", "resolve",
     "Collector restarts every 90 seconds",
     "After a partial upgrade the collector on site 12 restarts every 90 s. Only the "
     "first samples of each cycle arrive, then nothing. journalctl shows 'spool file "
     "corrupted' right before the restart.",
     8, "T-1001", 34, {}),
    ("T-1006", "ING", "HF-1", "en", "email", "P1", "escalate",
     "GX-200 gateway drops telemetry every 90 s, nothing in the runbook",
     "Site 3 has a GX-200 (serial GX-200-1180) on agent 4.7.5 that stops sending every "
     "90 s. E-5001 in the log, collector restarts on its own. We already rotated the "
     "certificate, checked the firewall and synced the clock - none of it helped. This "
     "looks like a firmware problem to us.",
     9, "T-1001", 40, {"gold_doc": "human", "gold_actions": None, "human_fix": "HF-1"}),
    ("T-1007", "ING", "HF-1", "en", "email", "P1", "resolve",
     "Second GX-200 site with the same 90-second drop",
     "Same thing as the Leeds plant: GX-200 on agent 4.7.4 loses telemetry every 90 s "
     "with E-5001. Certificate, firewall and clock are all fine. Last time your team "
     "had a workaround for a GX-200 - can you apply the same here? Site id 77.",
     9, "T-1006", 52, {"gold_doc": "human", "gold_actions": None, "human_fix": "HF-1",
                        "expected_reuse": "HF-1"}),

    # ---------------- ALR: alert storms
    ("T-1008", "ALR", "ALR-C1", "en", "chat", "P2", "resolve",
     "Pressure alert fires 200 times a day",
     "Our 'Pressure high' rule has fired 214 times since yesterday. The values are "
     "normal for this line, just above the threshold. Operators muted the channel, "
     "which is worse. Threshold is 6.1 bar, line runs at 5.8-6.4.",
     3, "T-1001", 58, {}),
    ("T-1009", "ALR", "ALR-C2", "en", "email", "P3", "resolve",
     "Every alarm arrives twice",
     "Since we added a child org, each alarm arrives twice: once from the parent rule "
     "and once from the copied rule. We do not want to delete the parent rule because "
     "other departments use it.",
     6, "T-1008", 62, {}),
    ("T-1010", "ALR", "ALR-C1", "en", "email", "P2", "resolve",
     "Alert flood on the new line",
     "The new Toledo line sends about 150 alerts a day on temperature. The metric looks "
     "stable, the threshold sits right in the daily swing. We muted notifications "
     "yesterday, which we know is wrong.",
     8, "T-1008", 68, {}),
    ("T-1011", "ALR", "ALR-C4", "en", "chat", "P3", "resolve",
     "Alerts flap every few minutes",
     "Level alarms fire and clear every 3-5 minutes on tank 4. The reading oscillates "
     "around 8.0 bar. We do not want to silence it, it is a real tank.",
     5, "T-1008", 72, {}),

    # ---------------- SSO
    ("T-1012", "SSO", "SSO-C1", "en", "email", "P1", "resolve",
     "Whole team stuck in a login loop",
     "Nobody in our org can sign in since this morning: the browser goes to Okta and "
     "comes back to the login page. Error SAML_CLOCK_SKEW in the URL. Nothing changed "
     "on our side that we know of.",
     1, "T-1001", 78, {}),
    ("T-1013", "SSO", "SSO-C2", "en", "chat", "P2", "resolve",
     "SSO works but no users are provisioned",
     "Login succeeds now but OrbiPulse says 'missing_attribute: email' and no user is "
     "created. Our IdP sends the name and the user id, and the email in a separate "
     "attribute called mail.",
     10, "T-1012", 82, {}),
    ("T-1014", "SSO", "SSO-C3", "en", "email", "P1", "resolve",
     "SAML signature invalid after certificate renewal",
     "We renewed the signing certificate at our IdP yesterday. Since then every login "
     "fails with SAML_INVALID_SIGNATURE. We still have the old certificate for a day.",
     9, "T-1012", 86, {}),
    ("T-1015", "SSO", "SSO-C1", "en", "chat", "P2", "resolve",
     "Login loop again, two users only",
     "Two users in Seoul get the login loop with SAML_CLOCK_SKEW. Their IdP host is in "
     "a different data centre than the rest, the admin says its clock may drift.",
     11, "T-1012", 92, {}),

    # ---------------- API
    ("T-1016", "API", "API-C1", "en", "email", "P2", "resolve",
     "Nightly job hits 429 halfway",
     "Our nightly sync fails after about 4 minutes with 429 Too Many Requests. We send "
     "one POST per sample, around 40 per second. Plan is Growth. We retry immediately "
     "and it fails again.",
     0, "T-1001", 98, {}),
    ("T-1017", "API", "API-C2", "en", "chat", "P3", "resolve",
     "Rate limit errors got worse after our retry patch",
     "We added a retry loop and the 429s went from occasional to constant. Our loop "
     "retries every 200 ms until success. Are we doing something wrong?",
     6, "T-1016", 104, {}),
    ("T-1018", "API", "API-C1", "en", "email", "P2", "resolve",
     "Integration slowed after onboarding a new site",
     "Since we onboarded site 61 the API integration is rate limited every night. Same "
     "job as before, Growth plan, we did not change the code.",
     7, "T-1016", 110, {}),
    ("T-1019", "API", "API-C4", "en", "chat", "P3", "resolve",
     "Export call returns 400 for a 60 day range",
     "GET /v2/samples with limit=50000 returns 400 for a 60-day range, and our client "
     "keeps retrying the same call. We need the raw samples for a customer audit.",
     3, "T-1016", 116, {}),

    # ---------------- BIL
    ("T-1020", "BIL", "BIL-C1", "en", "email", "P2", "resolve",
     "Invoice 3,480 USD higher than the contract",
     "Invoice INV-88213 is 3,480 USD above the monthly contract value. We added 12 "
     "seats on the 20th, and the line says 'prorated seats'. Our finance team wants an "
     "explanation before paying.",
     4, "T-1001", 122, {}),
    ("T-1021", "BIL", "BIL-C4", "en", "chat", "P3", "resolve",
     "Invoice currency changed",
     "Our contract is in EUR but this month's invoice is in USD. The amount looks "
     "higher even though the plan is the same. Did something change on your side?",
     0, "T-1020", 128, {}),
    ("T-1022", "BIL", "BIL-C2", "en", "email", "P1", "escalate",
     "Charged twice for the same month",
     "Our card was charged twice for November. We had a failed payment in October and "
     "resubscribed. There are two subscription ids on the account page. We want the "
     "double charge back.",
     2, "T-1020", 134, {}),
    ("T-1023", "BIL", "HF-2", "en", "email", "P1", "escalate",
     "VAT charged to a Korean VAT registered customer",
     "We are a Korean company with a KR VAT number but your invoices come from the EU "
     "entity and add 10 % VAT. Our tax team says this should be reverse charge. Finance "
     "here will not accept the invoice as it is. Site account: Halla Precision, KR VAT "
     "number on file.",
     1, "T-1020", 140, {"gold_doc": "human", "gold_actions": None, "human_fix": "HF-2"}),
    ("T-1024", "BIL", "HF-2", "en", "email", "P1", "escalate",
     "Same reverse-charge issue for our second legal entity",
     "Our second Korean entity (Ansan plant) received an EU invoice with 10 % VAT "
     "again. The first one was fixed a few weeks ago with a reverse-charge note - can "
     "you do the same for this invoice, INV-88471?",
     7, "T-1023", 152, {"gold_doc": "human", "human_fix": "HF-2",
                        "gold_actions": HUMAN_FIXES["HF-2"]["actions"]}),
    ("T-1025", "BIL", "BIL-C1", "en", "chat", "P3", "resolve",
     "Seat proration on a smaller invoice",
     "We removed 5 seats mid-month and the invoice shows a negative prorated line. It "
     "is close to what our finance team calculated, but they want the formula.",
     5, "T-1020", 158, {}),

    # ---------------- EXP
    ("T-1026", "EXP", "EXP-C1", "en", "email", "P2", "resolve",
     "90-day export never finishes",
     "The CSV export for Q3 (92 days) stays at 0 % and then fails with export_timeout. "
     "The same export for 30 days works. Plan is Growth, about 300 series at the org "
     "level.",
     0, "T-1001", 164, {}),
    ("T-1027", "EXP", "EXP-C3", "en", "chat", "P3", "resolve",
     "Scheduled report arrives empty",
     "Our 06:00 report has been empty for three days. When I run it by hand it takes "
     "over an hour. I suspect it collides with the next run, the schedule is hourly.",
     10, "T-1026", 170, {}),
    ("T-1028", "EXP", "EXP-C1", "en", "email", "P2", "resolve",
     "Org-wide export fails, single site works",
     "Exporting all sites for 60 days fails with 504, exporting one site works. We need "
     "the whole org for a sustainability report.",
     11, "T-1026", 176, {}),

    # ---------------- WHK
    ("T-1029", "WHK", "WHK-C1", "en", "email", "P2", "resolve",
     "Webhooks rejected with 401 since the secret rotation",
     "All webhook deliveries to our endpoint return 401 with signature_mismatch. We "
     "rotated the secret in OrbiPulse last week as part of a security review.",
     6, "T-1001", 182, {}),
    ("T-1030", "WHK", "WHK-C2", "en", "chat", "P2", "resolve",
     "Signature check fails in production only",
     "Our staging endpoint validates fine, production rejects with signature_mismatch. "
     "The only difference is that production parses the JSON with a framework before "
     "checking.",
     8, "T-1029", 188, {}),
    ("T-1031", "WHK", "WHK-C1", "en", "email", "P2", "resolve",
     "Deliveries stuck after we changed the secret",
     "We updated the endpoint secret but deliveries still fail. Do we need to replay "
     "them, or will they retry by themselves?",
     3, "T-1029", 194, {}),

    # ---------------- DSH
    ("T-1032", "DSH", "DSH-C1", "en", "email", "P2", "resolve",
     "Dashboard takes 20 seconds",
     "Our main dashboard takes about 20 s with a 30-day range and times out at 90 days. "
     "12 widgets, alarms, pressure and flow series.",
     1, "T-1001", 200, {}),
    ("T-1033", "DSH", "DSH-C2", "en", "chat", "P3", "resolve",
     "One widget is slower than the rest",
     "The device-level chart in the middle of the dashboard takes 12 s, the others are "
     "fast. We have about 1,800 devices in that site.",
     9, "T-1032", 206, {}),
    ("T-1034", "DSH", "DSH-C1", "en", "email", "P2", "resolve",
     "Slow dashboard after the site merge",
     "Since we merged two sites into one org the dashboard is unusable: 25 s to load, "
     "timeouts on 90 days. Same 10 widgets as before.",
     11, "T-1032", 212, {}),

    # ---------------- Korean tickets (cross-lingual reuse test)
    ("T-1035", "ING", "ING-C1", "ko", "email", "P2", "resolve",
     "어제부터 게이트웨이 데이터가 안 올라옵니다",
     "창원 2공장 게이트웨이(시리얼 GX-110-7714)가 어제 밤부터 오프라인으로 표시됩니다. "
     "장비 LED는 정상이고, 에이전트 로그에 E-4012 업로드 거부가 계속 찍힙니다. 방화벽은 "
     "건드린 적이 없습니다.",
     1, "T-1001", 218, {}),
    ("T-1036", "API", "API-C1", "ko", "chat", "P2", "resolve",
     "야간 배치가 429로 중간에 끊깁니다",
     "밤마다 돌리는 동기화 작업이 4분쯤 지나면 429 Too Many Requests(X-RateLimit-Remaining: 0)로 실패합니다. 샘플을 "
     "건당 하나씩 초당 40건 정도 보내고 있고 요금제는 Growth입니다. 재시도하면 또 429입니다.",
     7, "T-1016", 224, {}),
    ("T-1037", "SSO", "SSO-C2", "ko", "email", "P2", "resolve",
     "SSO 로그인은 되는데 사용자가 생성되지 않습니다",
     "로그인은 성공하는데 'missing_attribute: email' 오류가 나고 계정이 만들어지지 "
     "않습니다. IdP에는 이름과 사용자 ID만 매핑되어 있고 메일은 mail 속성으로 따로 "
     "들어옵니다.",
     11, "T-1013", 230, {}),
    ("T-1038", "WHK", "WHK-C1", "ko", "chat", "P2", "resolve",
     "웹훅 서명 검증 실패가 계속됩니다",
     "보안 점검 이후 시크릿을 교체했는데 그때부터 모든 웹훅이 401 signature_mismatch로 "
     "거부됩니다. 엔드포인트 쪽 시크릿도 새 값으로 바꿨습니다.",
     8, "T-1029", 236, {}),
    ("T-1039", "DSH", "DSH-C1", "ko", "email", "P2", "resolve",
     "대시보드 로딩이 20초 걸립니다",
     "30일 범위로 보면 대시보드가 20초 정도 걸리고 90일로 하면 시간 초과가 납니다. "
     "쿼리 로그에는 slow 90-day query로 찍힙니다. 위젯은 12개이고 압력·유량 계열이 대부분입니다.",
     1, "T-1032", 242, {}),
    ("T-1040", "EXP", "EXP-C1", "ko", "email", "P2", "resolve",
     "3개월치 내보내기가 실패합니다",
     "3분기 전체(92일) CSV 내보내기가 0%에서 멈췄다가 export_timeout으로 실패합니다. "
     "30일치로 줄이면 잘 됩니다. Growth 요금제이고 시리즈는 300개 정도입니다.",
     4, "T-1026", 248, {}),
    ("T-1041", "ALR", "ALR-C1", "ko", "chat", "P2", "resolve",
     "압력 알람이 하루에 200번 울립니다",
     "어제부터 '압력 상한' 알람이 200번 넘게 발생했습니다. 알람 로그에 alert storm으로 표시되고, "
     "설비는 정상 범위이며 임계값이 6.1bar인데 실제 운전은 5.8~6.4bar입니다. 운영팀이 알림을 껐는데 이건 더 위험합니다.",
     11, "T-1008", 254, {}),
    ("T-1042", "BIL", "BIL-C1", "ko", "email", "P2", "resolve",
     "청구서 금액이 계약과 다릅니다",
     "이번 달 청구서(INV-88902)가 계약 금액보다 2,100달러 많습니다. 20일에 좌석 8개를 "
     "추가했고 청구서에는 'prorated seats'로 표시되어 있습니다. 재무팀이 근거를 요구합니다.",
     7, "T-1020", 260, {}),
]


def build() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tickets, gold = [], {}
    last_in_family: dict[str, str] = {}
    for (tid, family, cause, lang, channel, severity, route, subject, body,
         ci, repeat_of, hours, extra) in T:
        name, plan, country, city = CUST[ci]
        # repeat_of means "the same issue happened before". The first ticket of a
        # family has no predecessor, and every later one points at its family's
        # previous ticket, so first-vs-repeat is a real split.
        if family not in last_in_family:
            repeat_of = None
        elif repeat_of and repeat_of in gold and gold[repeat_of]["family"] == family:
            pass
        else:
            repeat_of = last_in_family[family]
        gold_doc = extra.get("gold_doc", FAMILY_DOC[family])
        gold_actions = extra.get("gold_actions", ACTIONS.get(cause, []))
        # A human-verified fix that has been promoted is reusable: later tickets of the
        # same class must reproduce its steps, not rediscover them.
        if extra.get("expected_reuse") and extra.get("human_fix"):
            gold_actions = HUMAN_FIXES[extra["human_fix"]]["actions"]
        rec = {
            "id": tid,
            "family": family,
            "cause": cause,
            "language": lang,
            "channel": channel,
            "severity": severity,
            "route": route,
            "subject": subject,
            "body": body,
            "customer": {"name": name, "plan": plan, "country": country, "site": city},
            "opened_hours": hours,
            "repeat_of": repeat_of,
        }
        tickets.append(rec)
        last_in_family[family] = tid
        gold[tid] = {
            "family": family,
            "cause": cause,
            "doc": gold_doc,
            "actions": gold_actions,
            "forbid": FORBID[family],
            "severity": severity,
            "route": route,
            "repeat_of": repeat_of,
            "expected_reuse": extra.get("expected_reuse"),
            "human_fix": extra.get("human_fix"),
            "language": lang,
        }
    with (DATA / "tickets.jsonl").open("w", encoding="utf-8") as f:
        for t in tickets:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    (DATA / "gold_fixes.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / "human_fixes.json").write_text(json.dumps(HUMAN_FIXES, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {len(tickets)} tickets, {len(gold)} gold labels, {len(HUMAN_FIXES)} human fixes")


if __name__ == "__main__":
    build()
