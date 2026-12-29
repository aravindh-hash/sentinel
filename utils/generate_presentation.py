from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt


OUTPUT = Path(__file__).parent / "generated" / "Sentinel_QA_Demo_AWS_Roadmap.pptx"


COLORS = {
    "navy": RGBColor(15, 23, 42),
    "blue": RGBColor(37, 99, 235),
    "teal": RGBColor(13, 148, 136),
    "green": RGBColor(22, 163, 74),
    "amber": RGBColor(217, 119, 6),
    "red": RGBColor(220, 38, 38),
    "slate": RGBColor(71, 85, 105),
    "light": RGBColor(248, 250, 252),
    "mid": RGBColor(226, 232, 240),
    "white": RGBColor(255, 255, 255),
    "dark": RGBColor(15, 23, 42),
}


def set_background(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_title(slide, title, subtitle=None):
    box = slide.shapes.add_textbox(Inches(0.6), Inches(0.35), Inches(12.0), Inches(0.7))
    tf = box.text_frame
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = title
    run.font.size = Pt(26)
    run.font.bold = True
    run.font.color.rgb = COLORS["dark"]
    p.alignment = PP_ALIGN.LEFT

    if subtitle:
        sbox = slide.shapes.add_textbox(Inches(0.6), Inches(0.95), Inches(12.0), Inches(0.5))
        stf = sbox.text_frame
        sp = stf.paragraphs[0]
        srun = sp.add_run()
        srun.text = subtitle
        srun.font.size = Pt(11)
        srun.font.color.rgb = COLORS["slate"]


def add_bullets(slide, left, top, width, height, bullets, font_size=20, color=None, level_step=0.24):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.clear()
    color = color or COLORS["dark"]

    for index, item in enumerate(bullets):
        if isinstance(item, tuple):
            level, text = item
        else:
            level, text = 0, item
        p = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        p.text = text
        p.level = level
        p.font.size = Pt(font_size - level * 2)
        p.font.color.rgb = color
        p.space_after = Pt(8)
        p.bullet = True
        if level:
            p.left_margin = Inches(level * level_step)
    return box


def add_banner(slide, text, left, top, width, height, fill_color, text_color=COLORS["white"], font_size=20):
    shape = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.color.rgb = fill_color
    tf = shape.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text
    run.font.size = Pt(font_size)
    run.font.bold = True
    run.font.color.rgb = text_color
    return shape


def add_box(slide, left, top, width, height, title, body, fill_color, title_color=COLORS["white"], body_color=COLORS["dark"]):
    shape = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.color.rgb = fill_color

    tf = shape.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    run = p.add_run()
    run.text = title
    run.font.size = Pt(18)
    run.font.bold = True
    run.font.color.rgb = title_color

    p2 = tf.add_paragraph()
    p2.text = body
    p2.font.size = Pt(12)
    p2.font.color.rgb = body_color
    return shape


def add_arrow_text(slide, x, y, w, h, text):
    shape = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.CHEVRON, x, y, w, h)
    shape.fill.solid()
    shape.fill.fore_color.rgb = COLORS["mid"]
    shape.line.color.rgb = COLORS["mid"]
    tf = shape.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text
    run.font.size = Pt(12)
    run.font.bold = True
    run.font.color.rgb = COLORS["dark"]
    return shape


def add_footer(slide, text):
    box = slide.shapes.add_textbox(Inches(0.6), Inches(6.9), Inches(12.0), Inches(0.3))
    tf = box.text_frame
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(9)
    run.font.color.rgb = COLORS["slate"]


prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)


# Slide 1
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_banner(slide, "Sentinel QA Copilot", Inches(0.6), Inches(0.7), Inches(4.4), Inches(0.75), COLORS["navy"], font_size=28)
add_bullets(
    slide,
    Inches(0.8), Inches(1.8), Inches(6.0), Inches(3.2),
    [
        "AI assistant for QA, triage, and bug analysis",
        "Combines JIRA bug data, knowledge base context, and LLM reasoning",
        "Supports natural language, typo tolerance, follow-up questions, and citations",
    ],
    font_size=21,
)
add_box(slide, Inches(7.1), Inches(1.4), Inches(5.2), Inches(3.4), "Tomorrow's Story", "1. How it works today\n2. Why the architecture is effective locally\n3. How we migrate safely to AWS\n4. What the end-state platform looks like", COLORS["white"], title_color=COLORS["blue"], body_color=COLORS["dark"])
add_footer(slide, "Prepared from current repo implementation and architecture docs")

# Slide 2
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "What Problem Sentinel Solves", "From manual bug triage to natural-language QA analysis")
add_box(slide, Inches(0.7), Inches(1.6), Inches(3.7), Inches(3.6), "Before", "Teams manually switch between JIRA, docs, chat history, and test assets. Answers are slow, fragmented, and inconsistent.", COLORS["red"])
add_box(slide, Inches(4.8), Inches(1.6), Inches(3.7), Inches(3.6), "Sentinel Today", "A single chat surface retrieves bug data, finds relevant knowledge, keeps conversation context, and returns grounded answers.", COLORS["teal"])
add_box(slide, Inches(8.9), Inches(1.6), Inches(3.7), Inches(3.6), "Business Outcome", "Faster triage, clearer risk visibility, better test focus, and a path to an enterprise QA assistant platform.", COLORS["blue"])
add_footer(slide, "Key positioning slide for product, QA, and engineering leadership")

# Slide 3
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "Current Local Architecture", "Single-machine deployment used for development and demo")
add_box(slide, Inches(0.6), Inches(1.5), Inches(2.2), Inches(3.9), "User + UI", "Streamlit UI\n• Chat interface\n• Bug mode / General mode\n• Scope chip\n• Loader states", COLORS["blue"])
add_arrow_text(slide, Inches(2.95), Inches(2.95), Inches(0.7), Inches(0.5), "Query")
add_box(slide, Inches(3.8), Inches(1.5), Inches(2.5), Inches(3.9), "Orchestration", "assistant_core.py\n• typo correction\n• filter extraction\n• follow-up context\n• fast path vs LLM", COLORS["teal"])
add_arrow_text(slide, Inches(6.45), Inches(2.95), Inches(0.7), Inches(0.5), "Calls")
add_box(slide, Inches(7.3), Inches(1.5), Inches(2.5), Inches(3.9), "Live Data", "jira_client.py\n• JIRA API v3\n• TTL cache 120s\n• parallel deep fetch\n• retry + fallback", COLORS["green"])
add_box(slide, Inches(10.0), Inches(1.5), Inches(2.6), Inches(1.8), "Knowledge Base", "LanceDB + embeddings\n• uploaded docs\n• vector search\n• citations", COLORS["amber"])
add_box(slide, Inches(10.0), Inches(3.6), Inches(2.6), Inches(1.8), "LLM", "Ollama + Qwen 2.5\n• answer synthesis\n• streaming output\n• local privacy", COLORS["navy"])
add_footer(slide, "Current local stack: Streamlit + Ollama + JIRA + LanceDB + local filesystem")

# Slide 4
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "How a Question Flows Through the System", "Deterministic where possible, LLM where necessary")
steps = [
    ("1. Input", "User asks a question in Bugs or General mode"),
    ("2. Normalize", "Auto-correct typos and normalize wording"),
    ("3. Parse", "Extract scope, sprint, assignee, priority, labels, components"),
    ("4. Decide", "Simple count questions can return fast; richer questions go to the LLM"),
    ("5. Gather", "Load cached/live JIRA data + KB excerpts + conversation history"),
    ("6. Answer", "LLM returns grounded analysis with links and context-aware reasoning"),
]
for idx, (title, body) in enumerate(steps):
    row = idx // 3
    col = idx % 3
    add_box(slide, Inches(0.7 + col * 4.2), Inches(1.7 + row * 2.2), Inches(3.6), Inches(1.6), title, body, COLORS["white"], title_color=COLORS["blue"])
add_footer(slide, "This is the core explanation slide for 'how things work now'")

# Slide 5
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "What Makes the Current Experience Strong", "The demo should emphasize product capabilities, not only components")
add_bullets(
    slide,
    Inches(0.8), Inches(1.5), Inches(5.8), Inches(4.8),
    [
        "Natural language interaction instead of rigid query syntax",
        "Typo-tolerant parsing for real user behavior",
        "Multi-turn context, including follow-up questions like 'of those' or 'list them'",
        "Grounded answers from live JIRA data plus knowledge base excerpts",
        "Streaming responses with visual feedback in the UI",
        "Deterministic fast path for simple counts; LLM reasoning for analysis-heavy questions",
    ],
    font_size=20,
)
add_box(slide, Inches(7.2), Inches(1.8), Inches(5.2), Inches(3.8), "Demo Examples", "• How many open bugs?\n• list high priroity bugs with componnet details\n• Why are we seeing so many failures in the UI component?\n• Out of which, how many are high priority?", COLORS["white"], title_color=COLORS["teal"], body_color=COLORS["dark"])
add_footer(slide, "Position this as a practical assistant for QA, managers, and engineers")

# Slide 6
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "Why We Need to Move Beyond Local", "The current architecture is effective for development and demos, but not the end state")
add_box(slide, Inches(0.8), Inches(1.7), Inches(3.8), Inches(4.0), "Current Limits", "• Single-machine dependency\n• Local file storage\n• Manual deployment and rollback\n• No horizontal scale\n• Manual LLM management\n• Limited observability and auditability", COLORS["red"])
add_box(slide, Inches(4.8), Inches(1.7), Inches(3.8), Inches(4.0), "Operational Risk", "A laptop or one server is fine for a demo, but not for reliability, compliance, or broader team adoption.", COLORS["amber"])
add_box(slide, Inches(8.8), Inches(1.7), Inches(3.8), Inches(4.0), "Migration Goal", "Preserve the current user experience while adding scale, security, managed infrastructure, resilience, and operational control.", COLORS["green"])
add_footer(slide, "This slide sets up the AWS migration as a maturity step, not a rewrite for its own sake")

# Slide 7
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "AWS Migration Principles", "How we move without breaking the product")
add_bullets(
    slide,
    Inches(0.8), Inches(1.5), Inches(6.0), Inches(4.8),
    [
        "Keep the user experience stable: same chat flows, same modes, same answer quality",
        "Move infrastructure in phases, starting with low-risk lift-and-shift",
        "Externalize secrets, storage, logging, and scaling concerns to AWS managed services",
        "Separate compute concerns over time: UI, API/orchestration, KB, and LLM services",
        "Add observability, backups, and operational controls from day one in cloud",
    ],
    font_size=20,
)
add_box(slide, Inches(7.2), Inches(1.9), Inches(5.1), Inches(3.5), "Migration Strategy", "Phase 1: ECS/Fargate + EFS + S3 + CloudWatch + Secrets Manager\n\nPhase 2: Microservices, Redis, vector DB, async workflows, stronger security and HA", COLORS["white"], title_color=COLORS["blue"])
add_footer(slide, "Messaging: evolve in layers, do not over-engineer the first cloud step")

# Slide 8
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "AWS Phase 1 Target", "Lift-and-shift with managed infrastructure and minimal app changes")
add_box(slide, Inches(0.7), Inches(1.5), Inches(2.4), Inches(4.6), "Ingress", "Route 53\nACM\nALB\nHTTPS entry", COLORS["blue"])
add_box(slide, Inches(3.4), Inches(1.5), Inches(2.8), Inches(4.6), "App Compute", "ECS/Fargate Streamlit service\n• 2-10 tasks\n• autoscaling\n• same UI app", COLORS["teal"])
add_box(slide, Inches(6.5), Inches(1.5), Inches(2.8), Inches(4.6), "LLM Compute", "Ollama service\n• GPU-backed runtime\n• internal load balancing\n• model cache on volume", COLORS["navy"])
add_box(slide, Inches(9.6), Inches(1.5), Inches(2.8), Inches(2.1), "Storage", "EFS for KB/uploads/generated\nS3 for backups/log archive", COLORS["green"])
add_box(slide, Inches(9.6), Inches(4.0), Inches(2.8), Inches(2.1), "Platform Ops", "CloudWatch\nSecrets Manager\nSSM Parameter Store\nIAM roles", COLORS["amber"])
add_footer(slide, "Phase 1 keeps the app mostly intact while removing single-machine risk")

# Slide 9
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "End Vision Architecture", "A scalable QA intelligence platform on AWS")
add_box(slide, Inches(0.6), Inches(1.5), Inches(2.0), Inches(4.7), "Edge", "CloudFront\nRoute 53\nWAF\nTLS", COLORS["blue"])
add_box(slide, Inches(2.9), Inches(1.5), Inches(2.2), Inches(4.7), "Experience", "UI service\nStreamlit today\nPotential API-backed front end later", COLORS["teal"])
add_box(slide, Inches(5.4), Inches(1.5), Inches(2.2), Inches(4.7), "Core Services", "API/orchestration\nLLM service\nKB service\nJIRA sync jobs", COLORS["navy"])
add_box(slide, Inches(7.9), Inches(1.5), Inches(2.2), Inches(4.7), "Data Layer", "Redis cache\nVector DB\nRelational metadata\nS3 + EFS", COLORS["green"])
add_box(slide, Inches(10.4), Inches(1.5), Inches(2.2), Inches(4.7), "Platform", "Observability\nSecurity\nBackups\nAsync workflows\nHA / Multi-AZ", COLORS["amber"])
add_footer(slide, "End vision: a reliable, observable, enterprise-ready assistant platform")

# Slide 10
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "Migration Roadmap", "A practical sequence rather than a big-bang rewrite")
add_bullets(
    slide,
    Inches(0.8), Inches(1.5), Inches(12.0), Inches(5.4),
    [
        "Week 1: AWS account, VPC, IAM, secrets, baseline environments",
        "Week 2: Containerize Streamlit and Ollama, validate locally with Docker",
        "Week 3: Deploy ECS services, ALB, ECR images, staging environment",
        "Week 4: Add EFS/S3 persistence, verify restarts and state recovery",
        "Week 5: Monitoring, alarms, load testing, security hardening",
        "Week 6: Production rollout, DNS cutover, rollback plan, tuning",
        "Next stage: break out API, KB service, Redis cache, async jobs, advanced observability",
    ],
    font_size=20,
)
add_footer(slide, "This roadmap is aligned to the existing AWS architecture document")

# Slide 11
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "Target Outcomes", "What success looks like after migration")
add_box(slide, Inches(0.8), Inches(1.7), Inches(3.0), Inches(3.8), "User Outcomes", "• Faster access for more teams\n• Stable chat UX\n• Better trust through citations and consistency", COLORS["white"], title_color=COLORS["teal"])
add_box(slide, Inches(4.1), Inches(1.7), Inches(3.0), Inches(3.8), "Engineering Outcomes", "• Managed deploys\n• Logs, alarms, rollback paths\n• Easier service-level tuning", COLORS["white"], title_color=COLORS["blue"])
add_box(slide, Inches(7.4), Inches(1.7), Inches(3.0), Inches(3.8), "Platform Outcomes", "• Security and secrets management\n• Backup and disaster recovery\n• Multi-team adoption path", COLORS["white"], title_color=COLORS["green"])
add_box(slide, Inches(10.7), Inches(1.7), Inches(1.9), Inches(3.8), "Vision", "QA intelligence platform for triage, testing, insights, and automation", COLORS["navy"], title_color=COLORS["white"], body_color=COLORS["white"])
add_footer(slide, "Use this as the closing business value slide")

# Slide 12
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_background(slide, COLORS["light"])
add_title(slide, "Demo Talking Track", "Simple presenter notes for tomorrow")
add_bullets(
    slide,
    Inches(0.8), Inches(1.4), Inches(12.0), Inches(5.8),
    [
        "Start with the product story: one chat surface for bug data, team knowledge, and QA reasoning.",
        "Explain the current flow: Streamlit UI → orchestration layer → JIRA + KB + Ollama.",
        "Show two examples: a simple count and a reasoning-heavy bug question with typos.",
        "Transition to AWS with the message: the product is working, now we industrialize the platform.",
        "Describe Phase 1 as safe infrastructure hardening; describe the end vision as a scalable platform.",
        "Close on value: better triage speed, stronger governance, and readiness for broader adoption.",
    ],
    font_size=21,
)
add_footer(slide, "Deck generated automatically from repo context for presentation use")

OUTPUT.parent.mkdir(exist_ok=True)
prs.save(str(OUTPUT))
print(f"Created presentation: {OUTPUT}")
