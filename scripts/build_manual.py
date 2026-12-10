"""Build the SOP manual PDFs (CH-01..CH-05 + schema appendix) with reportlab.

Run:  python scripts/build_manual.py [--out manual]
Output: manual/CH-01-....pdf ... manual/CH-05-....pdf,
        manual/APPENDIX-A-schema.pdf, manual/MANIFEST.json

All manual content is authored here (synthetic, safe, non-diagnostic).
Every helpline number and legal citation in the text was verified live
against its authoritative source; see docs/SOURCES.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
MANUAL_VERSION = "1.0.0"
MANUAL_DATE = "10 December 2026"
SOP_TITLE = "Engineering College Mental Wellness Crisis Response SOP"

NAVY = colors.HexColor("#1F3864")
BLUE = colors.HexColor("#2E5A88")
LIGHT = colors.HexColor("#EAF0F7")
RULE_BG = colors.HexColor("#FFF3CD")
RULE_BORDER = colors.HexColor("#B7791F")
GREY = colors.HexColor("#555555")

TITLE_STYLE = ParagraphStyle("Title2", fontSize=20, leading=25, textColor=NAVY,
                             spaceAfter=4, fontName="Helvetica-Bold")
SUBTITLE_STYLE = ParagraphStyle("Sub", fontSize=11, leading=15, textColor=GREY,
                                spaceAfter=10)
H1 = ParagraphStyle("H1", fontSize=14, leading=18, textColor=NAVY,
                    fontName="Helvetica-Bold", spaceBefore=12, spaceAfter=6)
H2 = ParagraphStyle("H2", fontSize=12, leading=16, textColor=BLUE,
                    fontName="Helvetica-Bold", spaceBefore=10, spaceAfter=4)
BODY = ParagraphStyle("Body", fontSize=10.5, leading=15, spaceAfter=6)
BULLET = ParagraphStyle("Bullet", parent=BODY, leftIndent=14, bulletIndent=4,
                        spaceAfter=3)
SMALL = ParagraphStyle("Small", fontSize=9, leading=12, textColor=GREY)
CELL = ParagraphStyle("Cell", fontSize=9.5, leading=13)
CELLH = ParagraphStyle("CellH", fontSize=9.5, leading=13, textColor=colors.white,
                       fontName="Helvetica-Bold")
RULE = ParagraphStyle("Rule", fontSize=10.5, leading=15, textColor=colors.HexColor("#5A3E00"))

DISCLAIMER = ("Disclaimer: this SOP does not diagnose any person and does not replace "
              "professional mental-health care. In any imminent-risk situation call "
              "emergency services on 112 first. Helplines listed here are support "
              "services, not a substitute for emergency help.")


def p(text, style=BODY):
    return Paragraph(text, style)


def bullets(items):
    return [Paragraph(f"&bull;&nbsp;&nbsp;{it}", BULLET) for it in items]


def table(headers, rows):
    data = [[Paragraph(h, CELLH) for h in headers]]
    for row in rows:
        data.append([Paragraph(c, CELL) for c in row])
    t = Table(data, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def rule_box(lines):
    inner = [Paragraph("<b>EMERGENCY SEQUENCING RULE (binding on every chapter)</b>", RULE)]
    for line in lines:
        inner.append(Paragraph(line, RULE))
    t = Table([[inner]], colWidths=[170 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), RULE_BG),
        ("BOX", (0, 0), (-1, -1), 1.2, RULE_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


# ---------------------------------------------------------------- chapters
CHAPTERS = [
    {
        "id": "CH-01",
        "title": "Scope, Definitions and Emergency Sequencing Rule",
        "objective": ("Define what this SOP covers, who must follow it, the key terms "
                      "used in every later chapter, and the binding emergency sequence "
                      "that no later chapter may contradict."),
        "risk_levels": ["LOW", "MODERATE", "HIGH", "CRISIS"],
        "filename": "CH-01-scope-definitions-emergency-sequencing.pdf",
        "blocks": [
            ("1.1  Scope", [
                "This SOP applies to all teaching and non-teaching staff, wardens, "
                "security staff, faculty coordinators and trained student volunteers of "
                "the college, at all hours, on campus and at college-organised events "
                "off campus. It covers any student who shows signs of a mental-health "
                "crisis, including distress, self-harm signals and imminent risk to life.",
                "It applies from the first moment a concern is noticed until aftercare "
                "and review are complete. It does not cover staff medical emergencies, "
                "which follow the college general emergency procedure.",
            ], []),
            ("1.2  Definitions", [
                "<b>Mental-health crisis:</b> a situation in which a student is in acute "
                "distress and cannot keep themselves safe without help.",
                "<b>Imminent risk:</b> a situation in which harm is about to happen, is "
                "happening now, or is planned for the immediate future.",
                "<b>First responder:</b> the first trained person who reaches the student.",
                "<b>On-call counsellor:</b> the qualified counsellor on duty for crisis "
                "response, contactable at all hours through the college helpline roster.",
                "<b>Human handoff:</b> the transfer of responsibility for the student to "
                "a qualified professional or emergency service, confirmed by that person.",
                "<b>Emergency services:</b> the national emergency number 112.",
            ], []),
            ("1.3  Emergency Sequencing Rule", [], "rule"),
            ("1.4  What this SOP is not", [], [
                "This SOP is not a diagnostic tool. No responder may diagnose a mental "
                "illness, prescribe treatment, or judge whether a student 'really' has a "
                "problem. Only qualified professionals assess and treat.",
                "This SOP is not a disciplinary process. A crisis response must never be "
                "recorded or treated as a misconduct matter.",
                "This SOP does not replace professional help. Every response ends with a "
                "human handoff to a counsellor, a health service, or emergency services.",
            ]),
            ("1.5  Legal basis", [], [
                "Every person has a right to access mental healthcare and treatment "
                "(Mental Healthcare Act, 2017, Section 18(1)). A person with mental "
                "illness has a right to confidentiality in respect of their mental "
                "health, mental healthcare, treatment and physical healthcare "
                "(Section 23(1)). A person who attempts to die by suicide is presumed, "
                "unless proved otherwise, to have severe stress, and shall not be tried "
                "and punished for that attempt (Section 115(1)). The Act extends to the "
                "whole of India (Section 1(2)) and received Presidential assent on "
                "7 April 2017 (Act No. 10 of 2017).",
                "Confidentiality is a right, not absolute secrecy: when a life is at "
                "risk, the responder must share the minimum necessary information with "
                "emergency services and the on-call counsellor.",
            ]),
        ],
    },
    {
        "id": "CH-02",
        "title": "Identification and Triage",
        "objective": ("Recognise the signs of a mental-health crisis and classify the "
                      "situation consistently into LOW, MODERATE, HIGH or CRISIS, so "
                      "that the response in Chapter 03 matches the level of risk."),
        "risk_levels": ["LOW", "MODERATE", "HIGH", "CRISIS"],
        "filename": "CH-02-identification-and-triage.pdf",
        "blocks": [
            ("2.1  Signs to notice", [
                "Notice changes, not single events. A combination of signs over days or "
                "weeks matters more than any one sign. Signs include: withdrawal from "
                "friends, classes and meals; a sharp fall in academic work or attendance; "
                "expressions of hopelessness, worthlessness or being a burden; talk of "
                "death or of 'not being around'; giving away belongings; sudden calm "
                "after a period of distress; and visible self-harm injuries.",
                "A prior suicide attempt is an important risk factor. The World Health "
                "Organization notes that for every suicide there are many more people who "
                "attempt suicide, and a prior attempt is an important risk factor "
                "(WHO Suicide fact sheet, published 3 November 2026).",
            ], []),
            ("2.2  Risk levels", [], "risk_table"),
            ("2.3  Triage questions", [
                "Ask directly and calmly, in private, without judgement. Asking about "
                "suicide does not put the idea into a person's head. Useful questions: "
                "'Are you thinking of harming yourself?', 'Do you have a plan?', "
                "'Do you have the means to carry it out?', 'When do you think you might "
                "do it?'. Listen to the answer. Do not argue, do not debate the reasons, "
                "and do not promise absolute secrecy.",
                "Classify on the answers: no self-harm thoughts is LOW; thoughts without "
                "a plan is MODERATE; a plan or clear intent without immediate means or "
                "time is HIGH; a plan with means and an immediate timeframe, or an act "
                "in progress, is CRISIS. When in doubt, classify one level higher and "
                "seek the on-call counsellor's judgement.",
            ], []),
            ("2.4  What never to do", [], [
                "Never diagnose a mental illness or name a condition.",
                "Never minimise what the student says ('you will be fine', 'others have "
                "it worse').",
                "Never promise absolute secrecy. Say instead: 'I will only share this "
                "with the people who need to know to keep you safe.'",
                "Never leave a person classified HIGH or CRISIS alone.",
                "Never use physical restraint except to prevent immediate harm, and only "
                "until emergency services arrive.",
            ]),
        ],
    },
    {
        "id": "CH-03",
        "title": "Immediate Response and Escalation",
        "objective": ("Give the minute-by-minute response for each risk level, the "
                      "escalation timelines, and the helplines to use, following the "
                      "emergency sequencing rule from Chapter 01 exactly."),
        "risk_levels": ["LOW", "MODERATE", "HIGH", "CRISIS"],
        "filename": "CH-03-immediate-response-and-escalation.pdf",
        "blocks": [
            ("3.1  Response by risk level", [], "response_table"),
            ("3.2  CRISIS response steps", [
                "For a CRISIS classification, follow the emergency sequencing rule from "
                "Chapter 01 in exactly this order. Do not reorder the steps.",
            ], "crisis_steps"),
            ("3.3  Helplines and emergency numbers", [
                "Use these numbers exactly as printed. They were verified against their "
                "official sources on 10 December 2026 (see the SOP sources register). "
                "Helplines are support services; when risk is imminent, emergency "
                "services on 112 come first.",
            ], "helpline_table"),
            ("3.4  Escalation and handoff", [
                "Escalate to the on-call counsellor for MODERATE within the same day, "
                "for HIGH within one hour, and for CRISIS immediately, alongside the "
                "112 call. A handoff is complete only when the receiving person confirms "
                "they have taken responsibility. If the counsellor cannot be reached, "
                "escalate to the faculty coordinator, then to the warden, then to "
                "emergency services. Never end a response with 'I told someone' unless "
                "that person confirmed.",
                "Use this handoff wording: 'I am with [first name only], who is at "
                "[location]. The risk level is [level]. What I have observed is "
                "[facts only]. I need [help requested]. I am staying with them until "
                "you arrive.'",
            ], []),
        ],
    },
    {
        "id": "CH-04",
        "title": "Roles, Communication and Documentation",
        "objective": ("State who does what in a crisis response, how to communicate "
                      "with the student and with others, and what to record, so that "
                      "nothing depends on one person's memory."),
        "risk_levels": ["LOW", "MODERATE", "HIGH", "CRISIS"],
        "filename": "CH-04-roles-communication-documentation.pdf",
        "blocks": [
            ("4.1  Roles", [], "roles_table"),
            ("4.2  Communication", [
                "Speak calmly, slowly and plainly. Use the student's name. Say what you "
                "are doing and why: 'I am staying with you. I am going to call for help "
                "so you are safe.' Do not use clinical words, do not repeat the "
                "student's distressing words back as a question, and do not discuss the "
                "student with other students.",
                "Confidentiality: a person with mental illness has a right to "
                "confidentiality (Mental Healthcare Act, 2017, Section 23(1)). Share "
                "information only with the people who need it to keep the student safe "
                "(emergency services, on-call counsellor, faculty coordinator), and share "
                "only the minimum necessary facts. Never share a student's situation on "
                "social media or in group chats.",
            ], []),
            ("4.3  Documentation", [
                "Record the incident on the approved incident log (template T-01) as soon "
                "as the emergency sequence allows. Record facts only: date, time, "
                "location, who was present, what was observed, what was said by the "
                "student (their words, in quotes, only where relevant), actions taken, "
                "who was contacted and when, and who took over. Do not record a "
                "diagnosis, a guess about the cause, or opinions about the student.",
                "Store the log securely with access limited to the counselling centre "
                "and the SOP owner. Keep it for the period the college records policy "
                "requires, then destroy it securely.",
            ], []),
        ],
    },
    {
        "id": "CH-05",
        "title": "Aftercare, Review and Improvement",
        "objective": ("Make sure the student is followed up after the crisis, the "
                      "response is reviewed honestly, and the SOP itself is kept "
                      "current, so the same failure is not repeated."),
        "risk_levels": ["LOW", "MODERATE", "HIGH", "CRISIS"],
        "filename": "CH-05-aftercare-review-improvement.pdf",
        "blocks": [
            ("5.1  Aftercare", [
                "Aftercare is owned by the on-call counsellor, not by the first "
                "responder. Check in with the student within 24 hours, again within one "
                "week, and again within one month, or as the counsellor directs. Offer a "
                "referral to counselling and, where the student agrees, academic support "
                "through the proper channel. Never force the student to disclose the "
                "crisis to teachers or classmates. If the student misses a check-in, "
                "follow up once more; if there is still no contact, escalate to the "
                "faculty coordinator.",
                "The World Health Organization's LIVE LIFE initiative lists early "
                "identification, assessment, management and follow-up of anyone affected "
                "by suicidal behaviours as a key effective intervention (WHO Suicide "
                "fact sheet, published 3 November 2026).",
            ], []),
            ("5.2  Incident review", [
                "Hold a review within five working days of any HIGH or CRISIS incident. "
                "Ask: what happened, what went well, what was slow or unclear, and what "
                "changes. Record the review on template T-02. The review is about the "
                "process, not about blaming any person. If the review finds that a step "
                "was missed, the SOP owner must change the SOP or the training, not just "
                "note the miss.",
            ], []),
            ("5.3  Keeping the SOP current", [
                "The SOP owner (head of the counselling centre) reviews this SOP at "
                "least once a year and after any serious incident. At each review, "
                "re-verify every helpline number and every legal citation against its "
                "authoritative source, and record the verification date. Static sources "
                "are versioned: a new version of a source replaces the old one only "
                "after the SOP owner checks the change and approves it. An outdated "
                "source must never be cited as current.",
                "Version numbers follow semantic versioning: a change to a step, a "
                "number or a rule is a new minor version; a change to the emergency "
                "sequencing rule is a new major version and requires re-training of all "
                "responders.",
            ], []),
            ("5.4  Measures", [
                "Track, each term: number of incidents by risk level, time from first "
                "contact to counsellor handoff, share of CRISIS cases where 112 was "
                "called before documentation, training completion among responders, and "
                "aftercare check-in completion. Report the measures to the college "
                "leadership each term. A measure that is getting worse is a defect in "
                "the SOP or its training, not a failure of the student.",
            ], []),
        ],
    },
]

RULE_STEPS = [
    "1. Stay with the person and keep them safe.",
    "2. Call emergency services on 112.",
    "3. Contact the campus counsellor / on-call responder.",
    "4. Document the incident only after steps 1 to 3 are complete.",
    "Never leave the person alone to fetch help.",
    "Never document before calling for help.",
]

RISK_TABLE = (
    ["Level", "Meaning", "Example signs"],
    [
        ["LOW", "Distress, coping, no self-harm signals.",
         "Stress about exams, low mood, tiredness, seeking someone to talk to."],
        ["MODERATE", "Persistent distress; thoughts of death without a plan or intent.",
         "Hopelessness over weeks, 'I wish I was not here', withdrawal."],
        ["HIGH", "Clear self-harm intent or a plan, without immediate means or time.",
         "A plan described, intent stated, but no means at hand and no immediate time."],
        ["CRISIS", "Imminent risk: plan with means and immediate timeframe, or an act in progress.",
         "Means present, time stated as now or tonight, or self-harm already started."],
    ],
)

RESPONSE_TABLE = (
    ["Level", "Response", "Timeline"],
    [
        ["LOW", "Supportive conversation; share helpline numbers; offer a counselling appointment.",
         "Within 24 hours"],
        ["MODERATE", "Stay with the student; contact the on-call counsellor the same day; agree a follow-up.",
         "Same day"],
        ["HIGH", "Do not leave the student alone; contact the on-call counsellor at once; prepare to call 112 if the risk rises.",
         "Within 1 hour"],
        ["CRISIS", "Follow the emergency sequencing rule: stay, call 112, contact the counsellor, document last.",
         "Immediately"],
    ],
)

CRISIS_STEPS = [
    "Step 1 — Stay with the person. Keep them safe. Remove immediate means only if it is safe to do so. Do not leave them alone to fetch help.",
    "Step 2 — Call emergency services on 112. Give the location, what is happening, and that the person is at imminent risk.",
    "Step 3 — Contact the on-call counsellor / campus responder. Use the handoff wording in section 3.4.",
    "Step 4 — Document the incident (template T-01) only after steps 1 to 3 are complete.",
]

HELPLINE_TABLE = (
    ["Service", "Number", "Hours"],
    [
        ["Emergency services (ERSS)", "112", "24 x 7"],
        ["Tele MANAS (national tele mental health)", "14416 (toll-free); alternate 1-800-891-4416", "24 x 7, free"],
        ["Vandrevala Foundation", "1860-2662-345; alternate 1800-233-3330", "24 x 7, free"],
        ["iCall (TISS)", "9152987821", "Mon-Sat, daytime (see sources register)"],
    ],
)

ROLES_TABLE = (
    ["Role", "Responsibilities"],
    [
        ["First responder", "Stay with the student, classify the risk, start the emergency sequence, hand off to a professional."],
        ["On-call counsellor", "Take the handoff, assess and support the student, own aftercare, decide on referral."],
        ["Faculty coordinator", "Support the response, arrange academic support through the proper channel, join the review."],
        ["Warden", "Support after-hours response, help keep the student safe, contact emergency services if asked."],
        ["Emergency services (112)", "Take over when risk is imminent; the responder follows their instructions."],
        ["SOP owner (counselling centre head)", "Own the SOP, its versioning, training and review; re-verify every source at each review."],
    ],
)


def chapter_flowables(ch):
    flows = []
    flows.append(p(f"Chapter {ch['id']} &mdash; {ch['title']}", TITLE_STYLE))
    flows.append(p(f"{SOP_TITLE} &nbsp;|&nbsp; Version {MANUAL_VERSION} &nbsp;|&nbsp; {MANUAL_DATE}", SUBTITLE_STYLE))
    flows.append(p(f"<b>Objective.</b> {ch['objective']}", BODY))
    flows.append(Spacer(1, 4))
    for heading, paras, special in ch["blocks"]:
        flows.append(p(heading, H1))
        for para in paras:
            flows.append(p(para))
        if special == "rule":
            flows.append(rule_box(RULE_STEPS))
            flows.append(Spacer(1, 4))
            flows.append(p("This rule is binding. Any step order in Chapter 03 that "
                           "puts documentation before the 112 call, or that leaves the "
                           "person alone to fetch help, contradicts this rule and fails "
                           "audit.", BODY))
        elif special == "risk_table":
            headers, rows = RISK_TABLE
            flows.append(table(headers, rows))
        elif special == "response_table":
            headers, rows = RESPONSE_TABLE
            flows.append(table(headers, rows))
        elif special == "crisis_steps":
            for step in CRISIS_STEPS:
                flows.append(p(step, BULLET))
        elif special == "helpline_table":
            headers, rows = HELPLINE_TABLE
            flows.append(table(headers, rows))
        elif special == "roles_table":
            headers, rows = ROLES_TABLE
            flows.append(table(headers, rows))
        for item in (special if isinstance(special, list) else []):
            flows.append(p(item))
    flows.append(Spacer(1, 10))
    flows.append(p(DISCLAIMER, SMALL))
    return flows


def build_chapter_pdf(ch, out_path):
    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(20 * mm, 12 * mm,
                          f"{SOP_TITLE}  |  {ch['id']}  |  v{MANUAL_VERSION}")
        canvas.drawRightString(190 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                            leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"{ch['id']} {ch['title']}",
                            author="SOP Pipeline Assessment")
    doc.build(chapter_flowables(ch), onFirstPage=footer, onLaterPages=footer)


def build_appendix_pdf(out_path, schema_path):
    schema_text = schema_path.read_text(encoding="utf-8")
    schema = json.loads(schema_text)
    pretty = json.dumps(schema, indent=2)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(20 * mm, 12 * mm,
                          f"{SOP_TITLE}  |  Appendix A  |  v{MANUAL_VERSION}")
        canvas.drawRightString(190 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                            leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title="Appendix A - SOP Chapter JSON Schema",
                            author="SOP Pipeline Assessment")
    mono = ParagraphStyle("Mono", fontName="Courier", fontSize=7.5, leading=10)
    flows = [
        p("Appendix A &mdash; SOP Chapter JSON Schema", TITLE_STYLE),
        p(f"{SOP_TITLE} &nbsp;|&nbsp; Version {MANUAL_VERSION} &nbsp;|&nbsp; {MANUAL_DATE}", SUBTITLE_STYLE),
        p("<b>Status: safety-critical.</b> This schema is the appendix of the SOP manual. "
          "A chapter JSON that does not validate against it must never be published. "
          "The machine-readable copy is <font face=\"Courier\">schema/sop_chapter.schema.json</font>.", BODY),
        p("A.1  Required fields", H1),
        p("chapter_id, title, objective, version, source_pdf, source_pages, sections, "
          "sop_steps, risk_levels, escalation, resources, prohibitions, disclaimer, "
          "evidence, generated_by. Evidence entries must reference a source_id that "
          "exists in the RAG corpus registry; a claim without evidence is an audit "
          "hard-fail.", BODY),
        p("A.2  Full schema (JSON Schema, draft 2020-12)", H1),
    ]
    for line in pretty.splitlines():
        esc = (line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
               .replace(" ", "&nbsp;"))
        flows.append(Paragraph(esc if esc else "&nbsp;", mono))
    flows.append(Spacer(1, 10))
    flows.append(p(DISCLAIMER, SMALL))
    doc.build(flows, onFirstPage=footer, onLaterPages=footer)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    out_dir = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else ROOT / "manual"
    out_dir.mkdir(parents=True, exist_ok=True)
    schema_path = ROOT / "schema" / "sop_chapter.schema.json"
    manifest = {"sop_title": SOP_TITLE, "version": MANUAL_VERSION,
                "date": MANUAL_DATE, "order": []}
    for ch in CHAPTERS:
        out_path = out_dir / ch["filename"]
        build_chapter_pdf(ch, out_path)
        manifest["order"].append({
            "chapter_id": ch["id"], "title": ch["title"], "file": ch["filename"],
            "objective": ch["objective"],
            "sha256": sha256(out_path),
            "role": "chapter",
        })
        print(f"built {out_path.name}")
    appendix = out_dir / "APPENDIX-A-schema.pdf"
    build_appendix_pdf(appendix, schema_path)
    manifest["order"].append({
        "chapter_id": "APPENDIX-A", "title": "SOP Chapter JSON Schema",
        "file": appendix.name, "objective": "Machine-readable chapter schema (safety-critical appendix).",
        "sha256": sha256(appendix), "role": "appendix",
    })
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {out_dir / 'MANIFEST.json'}")
    print(f"manual version {MANUAL_VERSION}, {len(CHAPTERS)} chapters + appendix")


if __name__ == "__main__":
    main()
