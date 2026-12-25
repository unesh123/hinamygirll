"""Who is allowed to decide that a turn is a tool call.

The registry dump in the prompt let whatever brain answered pick tools, so a
flash-tier gateway turned "remind me to call Sile at 4:00" into a referral to
Siri, an isekai recommendation into `image_search Naruto`, a complaint about a
failed image into a new image job, and "stop generating" into another image job.
Every one of those is a routing decision made by a model that has no business
making it.

This module makes the decision with regular expressions instead. The default is
that no tool runs. A tool runs only when the owner's own words name the action,
and the parameters come out of this module rather than out of the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Iterable

from hinaa_api.models import ToolRequest

# Tools the model may never self-assign. Anything outside this set is left alone
# (preferences, artifact lookups, and slash commands are handled elsewhere).
GATED_TOOLS = {
    "read_outlook",
    "image_generate",
    "image_upscale",
    "image_relight",
    "image_search",
    "web_search",
    "web_answer",
    "deep_research",
    "reminder.create",
    "document_generate",
    "pdf_generate",
    "design_website",
    "youtube_playback_request",
    "browser_execute_task",
    "browser_navigate",
    "browser_click",
    "browser_type",
    "browser_extract",
    "browser_scroll",
    "browser_press_key",
    "computer_operator",
    "ui_control",
    "coding_agent",
    "clean_room_loop",
    "terminal_hands",
    "html_anime_generate",
    "render_code_animation",
    "create_motion_video",
    "mobile_run_task",
    "customgpt_query",
    "ultra_file_write",
    "file_list",
    "video_create",
    "server_start",
    "shell_run",
    "agent_spawn",
    "browser_screenshot",
}

# Gated calls whose every required parameter this module reads out of the owner's
# words. Anything a call still needs from the model — a search query, a document
# topic — is not here, because then the model is choosing the work again.
SELF_SPECIFIED = {
    "read_outlook": ("limit",),
    "image_generate": ("prompt",),
    "reminder.create": ("title", "at"),
    "design_website": ("brief",),
    "html_anime_generate": ("logline",),
    "render_code_animation": ("title",),
    "mobile_run_task": ("task",),
    "ultra_file_write": ("filename", "content"),
    "file_list": ("path",),
    "video_create": ("prompt",),
    "server_start": ("port", "dir_path"),
    "agent_spawn": ("name", "task"),
    "browser_screenshot": ("url",),
    "youtube_playback_request": ("query",),
    "browser_execute_task": ("goal",),
    "browser_navigate": ("url",),
    "browser_scroll": ("direction",),
    "browser_press_key": ("key",),
    "computer_operator": ("action",),
    "terminal_hands": ("command",),
    "customgpt_query": ("query",),
    "browser_cloud_agent": ("task",),
}


def _any_kept(kept: list[Any], names: Iterable[str]) -> bool:
    return any(getattr(req, "toolName", None) in names for req in kept)


def _already_kept(kept: list[Any], name: str) -> bool:
    return _any_kept(kept, (name,))


def _selects_asset(parameters: Any) -> bool:
    return isinstance(parameters, dict) and bool(
        parameters.get("reference_images") or parameters.get("reference_asset_id")
    )

IMAGE_NOUNS = (
    r"(?:imges?|images?|imgs?|pictures?|photos?|pics?|pv|pvs|posters?|"
    r"wallpapers?|artworks?|drawings?|sketch(?:es)?|चित्र|तस्वीरें|फोटो)"
)
GENERATE_VERBS = r"(?:generate|generte|genrate|generat|gnr8|creat(?:e|ing)?|draw|paint|sketch|render|illustrate|design|make|बनाओ|बनाऊ|बनाइए|बनाइदेऊ)"
FETCH_VERBS = r"(?:show|sho|display|find|search|get|fetch|bring|see|look\s+for|send\s+me|give\s+me|भेज|दिखा|ढूँढ|खोज|लाओ)"
TIME_UNITS = r"(?:minutes?|mins?|hours?|hrs?|seconds?|days?|weeks?)"

# Verbs that already name a picture. "draw goku" needs no noun to prove it is a
# generation request, while "make" and "create" do.
VISUAL_VERBS = r"(?:draw|paint|render|sketch|illustrate)"
HEAD_VERBS = rf"(?:generate|generte|genrate|generat|gnr8|creat(?:e|ing)?|{VISUAL_VERBS}|design|make|बना(?:ओ|इए|ऊ|इदेऊ))"
FILLERS = (
    r"(?:please|pls|kindly|can\s+you|could\s+you|would\s+you|will\s+you|"
    r"hey|hi|hello|now|also|just|babe|jaan|baby|"
    r"go\s+(?:ahead\s+and\s+|and\s+(?:f(?:uck|ucking)\s+)?)?)"
)
CONNECTORS = r"(?:of|for|featuring|with|showing|depicting|about)"
QUALITY_WORDS = r"(?:ultra|8k|4k|2k|hd|fhd|masterpiece|high\s+quality|best\s+quality)"
COUNT_WORDS = r"(?:two|three|four|five|six|seven|eight|nine|ten)"

# Talking *about* the tools instead of asking for one. A turn that mentions a
# past action, a failure, or an imperative to halt is never a tool request,
# however many nouns from the lists above it happens to contain.
META_FRAMING = re.compile(
    r"""(?ix)
    \b (?:
        why | how\s+come | what\s+happened | didn'?t | dont | don'?t | do\s+not |
        never | stop | quit | cancel | abort | pause\s+(?:generating|generation|image|task|pipeline|work) | enough | useless | broken |
        fail(?:ed|ing|ure)? | error | wrong | not\s+working | wasn'?t | weren'?t |
        i\s+asked | i\s+wanted | instead\s+of | yesterday | earlier | last\s+time |
        (?:once\s+)?again[,:\s]+(?:you|stop|i\s+didn'?t|it\s+failed|broken)|not\s+again |
        supposed | should\s+have | can'?t | cannot | fix | debug |
        suggest | recommend | recommendation | any\s+ideas | what\s+should |
        do\s+you\s+(?:have|support|can) | can\s+you\s+really | is\s+it\s+true
    ) \b
    """
)

_CAPABILITY_INQUIRY = re.compile(
    r"""(?ix)
    ^\s*(?:can|could|do|are|will)\s+you\s+(?:generate|make|create|build|prepare|support|do|render|animate|edit|export)?\s*(?:a\s+|an\s+|me\s+)?(?:pdfs?|docx?|documents?|reports?|decks?|slides?|presentations?|spreadsheets?|excels?|sheets?|images?|pictures?|videos?|animations?|reels?|websites?|apps?|files?)\s*[?]?\s*$
    | ^\s*(?:(?:hey\s+)?hinaa?[\s,]+)?what\s+(?:kind|kinds|type|types|sort|sorts|format|formats|features?|tools?|things?|media|files?|videos?|animations?|projects?|capabilit\w*|pipelines?|workflows?)(?:\s+(?:of|and|for|on|about|with)\s+[a-z0-9_\s,&/-]{1,65})?\s+(?:can|could|do|are)\s+you(?:\s+(?:actually|currently|even|really))?\s+(?:create|make|generate|build|render|animate|edit|support|do|offer|have|run|use)(?:\s+now|\s+currently|\s+today)?\s*,?\s*(?:hinaa?)?\s*[?]?\s*$
    | ^\s*(?:(?:hey\s+)?hinaa?[\s,]+)?(?:what\s+(?:are|is)\s+(?:your|their|hinaa?'s)|tell\s+me\s+about\s+your|explain\s+your|list\s+your)\s+(?:actual\s+|real\s+|current\s+|built[- ]?in\s+)?(?:capabilit\w*|capacit\w*|feature\w*|function\w*|skill\w*|tool\w*|abilit\w*)\s*,?\s*(?:hinaa?)?\s*[?]?\s*$
    | ^\s*(?:no+[,\s.!]*)*(?:i\s+mean|i\s+meant|your\s+(?:actual|real|current)|not\s+those|no\s+your)\s+(?:your\s+)?(?:actual\s+|real\s+|current\s+)?(?:capabilit\w*|capacit\w*|feature\w*|tools?|skills?|functions?)[.!?,\s]*$
    """
)
_EDITKIT_ASK = re.compile(
    r"""(?ix)
    \b(?:editkit|multi[- ]?shot\s+(?:video|reel|edit)|beat[- ]?(?:sync(?:ed)?|locked)\s+(?:edit|cut|montage)|assemble\s+(?:the\s+)?(?:clips|shots)|timeline[- ]?json)\b
    """
)

ABORT = re.compile(
    r"""(?ix)
    ^ \s*
    (?:
        (?:please\s+|ok(?:ay)?\s+|hey\s+)?
        (?:stop|cancel|abort|pause|quit|halt|never\s+mind|nvm)
        (?:\s+(?:generating|generation|it|that|this|please|the\s+\w+))?\b
      | i\s+(?:didn'?t|did\s+not)\s+ask(?:\s+for)?\b
      | (?:that\s+)?wasn'?t\s+what\s+i\s+asked\b
      | (?:don'?t|do\s+not)\s+(?:generate|create|draw|make|search|fetch)\b
    )
    """
)

SLASH_COMMAND = re.compile(r"^\s*/[a-zA-Z][\w-]*\b")

_REMIND = re.compile(r"(?i)\b(?:remind\s+me|reminder|set\s+(?:a\s+)?(?:reminder|alarm)|wake\s+me)\b")
_WEB = re.compile(
    r"""(?ix) \b (?: search(?:\s+the\s+web|\s+online|\s+for)? | google(?:\s+search)? | look\s+(?:it\s+)?up |
        web\s*search | latest\s+(?:news|episode|release|version|developments?|anime|animes|isekai|\w+) |
        find\s+(?:the\s+)?latest | current\s+(?:news|\w+) | what'?s\s+(?:new|trending|happening) | on\s+the\s+web ) \b"""
)
_RESEARCH = re.compile(r"(?ix)^\s*(?:please\s+)?(?:research|investigate|dig\s+into|look\s+into)\s+\S")
_DOCUMENT = re.compile(
    r"""(?ix) \b (?: pdfs? | docx? | document(?:s|ation)? | report\s+files? | slides? |
        decks? | word\s+docs? | excels? | spreadsheets? | sheets? | csvs? ) \b"""
)
_DOCUMENT_ASK = re.compile(
    r"(?ix) \b(?:make|create|generate|write|prepare|build|turn\s+\w+\s+into|export|download)\b[^.?!]*\b"
    r"(?:pdfs?|docx?|documents?|reports?|decks?|slides?|spreadsheets?|excels?|sheets?|csvs?)\b"
    r"|\b(?:advanced\s+pdf|pdf\s+format|report\s+format|presentation\s+format|high-level\s+pdf)\b"
)
_DOCUMENT_META_COMPLAINT = re.compile(
    r"""(?ix)
    \b(?:why\s+(?:did|didn'?t|is|are|was)|how\s+come|what\s+happened\s+to|what\s+happened\s+with)\b[^.?!]*\b(?:pdfs?|docx?|documents?|reports?|decks?|slides?|files?)\b
    | \b(?:pdfs?|docx?|documents?|reports?|decks?|slides?|generator|builder)\s+(?:is|are|was|were|keeps?)?\s*(?:broken|fail(?:ed|ing)?|error|wrong|not\s+working|corrupt(?:ed)?)\b
    | \bwhy\s+can'?t\s+you\s+(?:make|create|generate|build)\b
    | \b(?:do\s+you\s+support|can\s+you\s+support|are\s+you\s+able\s+to\s+support)\b
    """
)
# Two registered tools build documents and the injector picks between them, so
# "make me a pdf" sanctions the family. Naming one of them would drop the other
# and leave a genuine document request with no tool at all.
_DOCUMENT_FAMILY = frozenset({"document_generate", "pdf_generate", "create_gamma_presentation"})
# "Design" names both a picture and a page, and a page is the bigger ask, so this
# is matched before the image branch: "design a landing page with a hero section"
# wants one HTML file, not a rendered image of one.
_WEBSITE = re.compile(
    r"""(?ix) \b (?: build | create | design | make | develop | generate | code | write |
        lay\s+out | put\s+together | give\s+me | i\s+(?:want|need) ) \b [^.?!]* \b
        (?: web\s*site | web\s*page | landing\s*page | home\s*page | portfolio\s*site |
            (?:a|an|the|my|one|full|complete|whole|simple|new)\s+site ) \b"""
)
_HTML_ANIME = re.compile(
    r"""(?ix) \b (?: build | create | design | make | develop | generate | code | write | draw | animate ) \b [^.?!]* \b
        (?: anime(?:\s+(?:scene|short|clip|film|animation|video))? | html[\s-]?anime | hyperframes |
            (?:cinematic\s+)?(?:video|animation)\s+(?:in\s+code|by\s+code|using\s+code|without\s+(?:video\s+)?(?:models?|diffusion|ai\s+video)) ) \b"""
)
_MOTION_VIDEO = re.compile(
    r"""(?ix) \b (?: build | create | design | make | develop | generate | render ) \b [^.?!]* \b
        (?: motion\s+video | motion\s+graphics | animated\s+explainer | explainer\s+video ) \b"""
)
_VIDEO_CREATE_ASK = re.compile(
    r"""(?ix) \b (?: build | create | design | make | generate | render | export ) \b [^.?!]*
        \b (?: mp4 | bridal\s+reel | video\s+reel | animation\s+mp4 |
               (?: gold | sparkle | bridal | neon | confetti ) \s+ (?: \w+\s+ ){0,3} (?: animation | video | reel | mp4 ) ) \b"""
)
_CODE_ANIMATION_ASK = re.compile(
    r"""(?ix) \b (?: build | create | design | make | generate | render | export ) \b [^.?!]*
        (?: \b via\s+playwright\b | \b playwright\b[^.?!]*\bffmpeg\b |
            \bkinetic[\s-]+typography\b[^.?!]*(?:\b(?:mp4|video|animation|preview|reel|song)\b|$) |
            \b (?: in\s+code | by\s+code | html\s+animation | canvas\s+animation ) \b[^.?!]*\b(?:mp4|video|render)\b |
            \b render\s+(?: a\s+|an\s+ )?(?:\d+\s*(?:s|sec|second|seconds)\s+)?mp4\b )"""
)
_ULTRA_FILE_WRITE_ASK = re.compile(
    r"""(?ix) \b (?: write | create | save ) \b [^.?!]*?
        (?: \b file\s+(?: called\s+|named\s+)? | \b in\s+(?: the\s+|my\s+)? (?: workspace | exports ) \b | \s )
        ( [\w\-/]+ \.(?: txt | md | json | csv | log | html | css | js ) ) \b"""
)
_FILE_LIST_ASK = re.compile(
    r"""(?ix) \b (?: show | list | view | display | check | what\s+are ) \b [^.?!]*?
        \b files \s+ in \s+ (?: my\s+|the\s+|ultra\s+ )? (?: workspace | exports | hinaa-ultra | directory ) \b"""
)
_SERVER_START_ASK = re.compile(
    r"""(?ix) (?: \b (?: start | launch | run | host | serve ) \b [^.?!]*? (?: port\s+(\d{2,5}) | :(\d{2,5}) )
              | \b serve \s+ ( [\w\-/]+ ) \s+ on \s+ (?: port\s+ )? (\d{2,5}) \b )"""
)
_AGENT_SPAWN_ASK = re.compile(
    r"""(?ix) \b (?: ask | tell | have | spawn(?:\s+agent)? | assign | delegate(?:\s+to)? ) \s+
        ( kira | nova | sage ) \b (?: \s+ to )? \s+ (.+?) \s*$"""
)
_SCREENSHOT_URL_ASK = re.compile(
    r"""(?ix) \b (?: take | capture | grab ) \s+ (?: a\s+ )? screenshot \s+ (?: of\s+ )?
        ( (?: https?:// | localhost:\d+ | 127\.0\.0\.1:\d+ ) [^\s]* )"""
)
_MOBILE_TASK = re.compile(
    r"""(?ix) \b (?: mobile | android | phone | emulator ) \b [^.?!]* \b (?: open | tap | click | check | install | test | control | run | type ) \b
        | \b (?: open | tap | click | check | install | test | control | run ) \b [^.?!]* \b (?: on\s+(?:my\s+)?(?:mobile|phone|android|emulator) ) \b"""
)
_FABRIC_UPSCALE = re.compile(r"(?ix)\b(?:up[\s-]?scal\w*|make\s+it\s+(?:bigger|sharper|4k|8k))\b")
_FABRIC_RELIGHT = re.compile(r"(?ix)\b(?:re-?light\w*)\b")

# "Generate Hina sitting in a cafe" asks for a picture without using the word.
# The lead verb plus a subject we already know is drawable is as explicit as an
# image noun, and unlike a noun mention it cannot be a recommendation ask.
_VISUAL_LEAD = re.compile(
    rf"(?ix) ^ \s* (?: hey\s+ )? (?: hinaa? [\s,]+ )? (?: please\s+ )?"
    rf"{HEAD_VERBS} \s+ \S"
)
# A variant of the picture he is pointing at. Which picture comes out of the
# selected-asset state, so the sentence itself carries no prompt to extract.
_VARIANT_ASK = re.compile(
    r"(?ix) \b (?: same\s+one | this\s+one | that\s+one | use\s+this | use\s+that ) \b"
    r" .* \b (?: darker | brighter | lighter | softer | sharper | better | different |"
    r" variation | variations | wearing | sitting | standing | looking | smiling | in | with | like ) \b"
)

_MEDIA_ASK = re.compile(
    r"""(?ix)
    \b(?:
        play | listen\s+to | put\s+on | stream | hear |
        gaana | gana | geet | बजाओ | सुनाओ | चलाओ
    )\b
    [^.?!]*?
    \b(?:
        music | songs? | tracks? | tunes? | albums? | audios? |
        lofi | lo-fi | beats? | youtube | spotify | soundcloud | playlists? | videos?
    )\b
    | ^\s*(?:please\s+)?(?:can\s+you\s+)?play\s+[a-zA-Z0-9_\s]{2,}\s*[.!?]?$
    | \b(?:play\s+(?:on\s+youtube|on\s+spotify|this\s+song|some\s+music))\b
    | \b(?:open\s+youtube|search\s+on\s+youtube|youtube\s+search)\b
    | \b(?:media\s+(?:play|pause|toggle|next|skip|prev|previous))\b
    """
)

_BROWSER_TASK_ASK = re.compile(
    r"""(?ix)
    \b(?:
        browse | browser | open\s+(?:the\s+)?(?:browser|website|webpage|page|url|link) |
        open\s+(?:https?://|www\.) |
        navigate\s+to | go\s+to\s+(?:https?://|www\.) |
        automate\s+(?:the\s+)?browser | browser\s+agent | browser\s+automation |
        browser-use | web\s+task | scrape\s+(?:the\s+)?(?:web|page|site) |
        click\s+(?:on\s+)?(?:the\s+)?(?:button|link|element) |
        type\s+into\s+(?:the\s+)?(?:input|box|field|textbox) |
        scroll\s+(?:down|up)\s+(?:on\s+the\s+)?(?:page|browser|screen|web) |
        scroll\s+(?:down|up) |
        search\s+(?:on\s+google|on\s+the\s+web|in\s+browser)
    )\b
    """
)

_TERMINAL_CMD_ASK = re.compile(
    r"""(?ix)
    \b(?:run|execute|exec)\s+
    (?:the\s+command\s+[:`]?\s*)?
    (.+?)
    \s+(?:in|on|through|using|via|from)\s+(?:the\s+|my\s+)?
    (?:terminal|shell|console|command\s*(?:line|prompt)|powershell|cmd|git\s+bash|wsl)\b
    |
    \b(?:run|execute|exec)\s+(?:the\s+)?(?:command|script|python\s+script|powershell\s+script|code)\s*[:`]?\s*(.+?)\s*$
    |
    \b(?:run|execute|exec)\s+(?:python|py|powershell|pwsh|bash|sh|node|deno|npm|pnpm|git|adb|curl)\s+(.+?)\s*$
    """
)

_COMPUTER_APP_ASK = re.compile(
    r"""(?ix)
    \b(?:
        open | launch | start | run | close | switch\s+to
    )\s+
    (?:
        application | app | program | software |
        spotify | chrome | edge | firefox | brave | notepad | calc | calculator |
        bluestacks | emulator |
        terminal | powershell | cmd | command\s+prompt | vs\s*code | vscode |
        discord | telegram | steam | slack | youtube | explorer | file\s+explorer | settings |
        camera | paint | word | excel | powerpoint |
        [a-zA-Z0-9_\-\.]{2,64}(?:\.exe|\s+(?:app|application|program|software))
    )\b
    | \b(?:computer\s+operator|desktop\s+operator|os\s+action|desktop\s+app|desktop\s+automation)\b
    | \b(?:media\s+(?:play|pause|toggle|next|skip|prev|previous|volume\s+up|volume\s+down|mute))\b
    | \b(?:next\s+(?:track|song)|previous\s+(?:track|song)|pause\s+music|resume\s+music|stop\s+music|mute\s+audio)\b
    """
)

_CODE_WORK_ASK = re.compile(
    r"""(?ix)
    \b(?:fix|patch|edit|refactor|debug|repair|update|rewrite|implement|modify|change)\b
    [^.?!]{0,140}?
    \b[\w\-]{1,60}(?:/[\w\-]{1,60})*\.(?:py|ts|tsx|js|jsx|html|css|json|md|java|cs|cpp|c|go|rs|sql|sh|bat|ps1|toml|yaml|yml)\b
    |
    \b(?:create|write|build|scaffold|generate)\b
    [^.?!]{0,140}?
    \b(?:a|an|the|new)?\s*[\w\- ]{0,60}?\b(?:file|script|module|program|game|app)\b[^.?!]{0,80}?
    \b[\w\-]{1,60}\.(?:py|ts|tsx|js|jsx|html|css|java|cs|cpp|go|rs|sql|sh)\b
    """
)

_CODE_FILE_PATH = re.compile(
    r"(?i)\b[\w\-]{1,60}(?:[/\\][\w\-]{1,60})*\.(?:py|ts|tsx|js|jsx|html|css|json|md|java|cs|cpp|c|go|rs|sql|sh|bat|ps1|toml|yaml|yml)\b"
)

_CLEAN_ROOM_ASK = re.compile(
    r"""(?ix)
    \b(?:reverse\s+engineer|reverse-engineer|clean\s+room|clean-room|rebuild\s+feature|reconstruct|rea\s+loop|oracle\s+rebuild)\b
    """
)

_DESKTOP_GUI_ASK = re.compile(
    r"""(?ix)
    \b(?:
        move\s+(?:the\s+)?(?:mouse|cursor)\s*(?:to|at)? |
        glide\s+(?:the\s+)?(?:mouse|cursor)\s*(?:to|at)? |
        (?:mouse|cursor)\s+(?:move|glide|position)\s*(?:to|at)? |
        (?:double|right|left|middle)\s+click |
        click\s+(?:at|on)?\s*\(?\d+[\s,]+\d+\)? |
        click\s+(?:the\s+)?(?:right|left|middle)\s+(?:mouse\s+)?button |
        drag\s+(?:the\s+)?(?:mouse|cursor|window)?\s*from |
        take\s+(?:a\s+)?(?:desktop\s+)?screenshot |
        capture\s+(?:the\s+)?(?:desktop|screen) |
        screen\s*shot |
        desktop\s+daemon |
        daemon\s+status
    )\b
    """
)

_FOLDER_FS_ASK = re.compile(
    r"""(?ix)
    \b(?:create|make|new|mkdir|build)\s+(?:a\s+)?(?:new\s+)?(?:folder|directory|dir)\b
    | \b(?:folder\s+named|named\s+["'].+?["']\s+on\s+(?:the\s+)?(?:local\s*)?[a-z]:?|drive|laptop)\b
    | \b(?:create|make)\s+(?:a\s+)?(?:new\s+)?folder\b
    """
)

_UI_ASK = re.compile(
    r"""(?ix)
    \b(?:switch|change|open|toggle|show|enter|go\s+to|dock|expand)\b.*?
    \b(?:mode|view|showroom|3d|avatar|workspace|vault|operate|tasks|terminal|hands|drawer|settings|memory|desktop|companion|window)\b
    | \b(?:terminal\s+hands|floating\s+companion|showroom\s+mode|work\s+mode|operate\s+mode|vault\s+mode|3d\s+avatar|3d\s+presence)\b
    """
)


# A leading visual verb plus a subject we know is drawable is enough on its own,
# but "generate a list of naruto episodes" names a character and still wants
# words. Only an explicit picture noun rescues that ask.
_TEXT_DELIVERABLE = re.compile(
    r"(?ix) \b (?: list | summary | summaries | episode(?:s)? | season(?:s)? | story | essay |"
    r" paragraph | ideas? | names? | code | script | translate | translation | meaning |"
    r" definition | quote(?:s)? | lyrics? | plot | explanation | notes? | article |"
    r" review | wiki | fandom | pdfs? | docx? | documents? | reports? | decks? | slides? | spreadsheets? | excels? | sheets? ) \b"
)

DEFAULT_KNOWN_SUBJECTS = (
    "hina", "hinaa", "mikasa", "mikasa ackerman", "gojo", "gojo satoru",
    "naruto", "goku", "eren", "levi", "sukuna", "tanjiro", "nezuko", "luffy", "zoro",
)


def _names_known_subject(lowered: str, known_subjects: Iterable[str]) -> bool:
    for name in (*DEFAULT_KNOWN_SUBJECTS, *known_subjects):
        if name and re.search(rf"(?i)\b{re.escape(name)}\b", lowered):
            return True
    return False


@dataclass
class ToolSanction:
    """What the owner's words authorized, with the parameters they imply."""

    allowed: set[str] = field(default_factory=set)
    parameters: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Sanctioned calls whose parameters were read out of conversation state
    # rather than out of his sentence, so the planned call is kept as built.
    resolved: set[str] = field(default_factory=set)
    abort: bool = False
    explicit: bool = False
    request_contract: dict[str, Any] | None = None
    document_formats: set[str] = field(default_factory=set)

    def permits(self, tool_name: str) -> bool:
        return tool_name in self.allowed


def _allow_document(sanction: ToolSanction) -> None:
    for name in _DOCUMENT_FAMILY:
        sanction.allowed.add(name)
        sanction.parameters[name] = {}


def _subject_after_verb(text: str) -> str | None:
    """The words the action verb is acting on.

    ``None`` means the sentence names no action verb at all; the empty string
    means it names one with nothing after it. The difference matters because
    falling back to the whole sentence is how his complaint ended up as the
    prompt.
    """
    match = re.search(rf"(?ix) \b{HEAD_VERBS}\b", text)
    if not match:
        return None
    return text[match.end() :].strip(" .,;!?")


def _apply(text: str, *patterns: str) -> str:
    out = text
    for pattern in patterns:
        out = re.sub(pattern, " ", out, flags=re.IGNORECASE | re.VERBOSE)
    return re.sub(r"\s+", " ", out).strip(" .,;:!?-")


def extract_image_subject(text: str) -> str | None:
    """The thing to draw, or None when the words don't name one.

    Returning None is the important branch: a failed extraction used to hand the
    vendor his complaint, so the picture came out describing a broken request.
    """
    candidate = _subject_after_verb(text)
    if candidate is None:
        candidate = text.strip(" .,;!?")
    if not candidate:
        return None

    candidate = _apply(
        candidate,
        # "please can you", "for me", "make me a picture" -> the me is not the subject.
        rf"""
        ^ \s* (?: {FILLERS} | for \s+ me | (?:a|an|the) \s+ (?:{IMAGE_NOUNS})
            | me | us | my | our )
        \b [,.]? \s*
        """,
        rf""" ^ \s* (?: {FILLERS} | for \s+ me | me | us ) \b [,.]? \s* """,
        # The batch size first, while the noun it hangs off is still there. The
        # low end of a range goes with it: "3 or 4 image" names four pictures,
        # not a subject that starts with "3 or".
        rf"""
        \b (?: \d{{1,2}} | {COUNT_WORDS} )
        (?: \s* (?: or | and | to | - | – | , ) \s* (?: \d{{1,2}} | {COUNT_WORDS} ) )?
        \s+ (?: {IMAGE_NOUNS} ) \b
        """,
        # Every remaining mention of the medium, with its article and connector:
        # "a picture of", "images", "the wallpaper for".
        rf"""
        (?: \b (?: a | an | the | some | few | couple \s+ of | my ) \s+ )?
        \b (?: {IMAGE_NOUNS} ) \b (?: \s+ {CONNECTORS} \b )? \s*
        """,
        rf""" \b (?: mode | quality | aspect \s+ ratio | ratio ) \s* :? \s*
              \w * (?: - \w+ ) * """,
        QUALITY_WORDS,
        # A trailing style request is instructions for the renderer, not the subject.
        rf"""
        \b (?: in | with | using ) \s+ (?: the \s+ )?
        (?: anime | realistic | cinematic | watercolor | digital | 3d [\s-]* art
          | cyberpunk | ghibli | sketch | oil \s+ painting | oil \s+ colour
          | pencil | pixel \s+ art )
        \b [^.!?]*
        """,
        rf""" (?: {FILLERS} | for \s+ me | too | as \s+ well | now | please )
              \b [,.]? \s* $ """,
    )

    # Whatever the strips left behind can start or end on a word that only made
    # sense next to the noun that was removed: "of a red fox", "cats with".
    for _ in range(4):
        stripped = _apply(
            candidate,
            rf""" ^ \s* (?: {CONNECTORS} | a | an | the | some | my | your | our | me | i
                      | and | that | this | in | to | of ) \b \s* """,
            rf""" \s+ (?: {CONNECTORS} | a | an | the | and | with | to | in | of | for )
                   \b \s* $ """,
        )
        if stripped == candidate:
            break
        candidate = stripped

    if not candidate:
        return None
    words = candidate.split()
    # Permit longer prompts for detailed visual/artistic descriptions
    has_artistic_clues = bool(
        re.search(
            r"(?i)(?:,|lighting|style|anime|manga|detailed|wearing|standing|sitting|background|sunset|hair|eyes|art|masterpiece|cinematic|portrait|illustration)",
            candidate,
        )
    )
    max_words = 120 if has_artistic_clues else 18
    max_chars = 900 if has_artistic_clues else 120
    if len(words) > max_words or len(candidate) > max_chars:
        return None
    if len("".join(words)) < 2:
        return None
    if re.search(r"(?i)\b(?:you|your|i|me|my)\b", candidate) and len(words) > 3 and not has_artistic_clues:
        return None
    if META_FRAMING.search(candidate):
        return None
    if candidate == candidate.casefold():
        candidate = candidate[0].upper() + candidate[1:]
    return candidate


def requested_count(text: str, *, maximum: int = 10, default: int = 1) -> int:
    """How many he asked for. Defaults to one rather than the vendor default."""
    numerals = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    match = re.search(
        rf"""(?ix) \b (?P<low> {COUNT_WORDS} | \d{{1,2}} ) \b \s*
        (?: (?: or | and | to | - | – ) \s*
            (?P<high> {COUNT_WORDS} | \d{{1,2}} ) \b \s* )?
        (?: {IMAGE_NOUNS} | variants? | versions? ) \b""",
        text or "",
    )
    if not match:
        return default

    def as_number(token: str) -> int:
        word = (token or "").casefold()
        if word in numerals:
            return numerals[word]
        return int(word) if word.isdigit() else 0

    # "3 or 4 images" is four pictures, not three; the low end is only what he
    # would settle for, and a plain "4 images" leaves `high` empty.
    count = max(as_number(match.group("low")), as_number(match.group("high")))
    if count < 1:
        return default
    return min(count, maximum)


def _reminder_title(text: str, at_phrase: str | None) -> str | None:
    body = re.sub(r"(?i)^\s*(?:please\s+)?(?:remind|set\s+(?:a\s+)?(?:reminder|alarm)|wake)\b", "", text)
    body = re.sub(r"(?i)^\s*(?:me|us)\b", "", body)
    body = re.sub(r"(?i)^\s*(?:to|that|i\s+must|i\s+have\s+to)\b", "", body)
    if at_phrase:
        body = body.replace(at_phrase, " ")
    body = re.sub(r"(?i)\b(?:today|tonight|tomorrow|this\s+(?:morning|afternoon|evening)|at\s+the\s+office|please|pls|babe)\b", " ", body)
    body = re.sub(rf"(?i)\b\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?\s*(?:o'?clock|{'TIME_UNITS'})?\b", " ", body)
    body = re.sub(rf"(?i)\bin\s+\d+\s+{TIME_UNITS}\b", " ", body)
    body = re.sub(r"\s+", " ", body).strip(" .,;:!?-")
    # Removing the time can expose the words that introduced the task.
    for _ in range(3):
        trimmed = re.sub(r"(?i)^(?:to|that|about|for|me|us|please)\b\s*", "", body)
        if trimmed == body:
            break
        body = trimmed.strip(" .,;:!?-")
    if not body or len(body.split()) > 12:
        return None
    return body[0].upper() + body[1:]


def _parse_when(text: str, now: datetime) -> tuple[datetime | None, str | None]:
    """Resolve a spoken time to a real datetime, or nothing if it isn't there."""
    specs: list[tuple[re.Pattern[str], str]] = [
        (re.compile(r"(?i)\bin\s+(\d+)\s*(minutes?|mins?|hours?|hrs?|days?|weeks?)\b"), "offset"),
        (re.compile(r"(?i)\b(?:by|at|around|@)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b"), "clock"),
        (re.compile(r"(?i)\b(\d{1,2}):(\d{2})\s*(am|pm)?\b"), "clock"),
        (re.compile(r"(?i)\b(\d{1,2})\s*(am|pm)\b"), "clock"),
        (re.compile(r"(?i)\b(?:today|tomorrow)\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b"), "clock"),
    ]
    tomorrow = bool(re.search(r"(?i)\btomorrow\b", text))
    for pattern, kind in specs:
        match = pattern.search(text)
        if not match:
            continue
        fields = list(match.groups()) + [None, None, None]
        if kind == "offset":
            amount, unit = int(fields[0]), str(fields[1]).lower()
            unit = unit.rstrip("s")
            if unit.startswith("min"):
                delta = timedelta(minutes=amount)
            elif unit.startswith("h"):
                delta = timedelta(hours=amount)
            elif unit.startswith("d"):
                delta = timedelta(days=amount)
            else:
                delta = timedelta(weeks=amount)
            return now + delta, match.group(0)
        hour, minute = int(fields[0]), int(fields[1] or 0)
        meridiem = str(fields[2] or "").lower()
        if meridiem == "pm" and hour < 12:
            hour += 12
        if meridiem == "am" and hour == 12:
            hour = 0
        if not meridiem and 1 <= hour <= 7 and not re.search(r"(?i)\bmorning\b", text):
            # "call Sile at 4:00" is four in the afternoon. The alternative is a
            # reminder that fires in the middle of the night, which is worse than
            # being wrong about a late-night errand nobody phrases this way.
            hour += 12
        if hour > 23 or minute > 59:
            continue
        base = now + timedelta(days=1) if tomorrow else now
        target = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target, match.group(0)
    named = {
        "noon": (12, 0),
        "midnight": (0, 0),
        "tonight": (20, 0),
        "this evening": (18, 0),
        "this afternoon": (15, 0),
        "this morning": (9, 0),
    }
    for phrase, (hour, minute) in named.items():
        if phrase in text.casefold():
            target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target <= now:
                target += timedelta(days=1)
            return target, phrase
    return None, None


def _slash_parameters(tool: str, args: str, now: datetime, verb: str = "") -> dict[str, Any]:
    """The arguments he typed after the verb, read back out of his own sentence.

    A slash command is where he names the action himself, so the subject is
    already in the text. Leaving these empty made the gate refuse the call the
    plan had filed for it: "/image a red fox" came back with nothing running.
    """
    if not args and verb not in ("screenshot", "daemon"):
        return {}
    if tool == "image_generate":
        return {"prompt": extract_image_subject(args) or args, "count": requested_count(args)}
    if tool == "design_website":
        return {"brief": args}
    if tool == "html_anime_generate":
        return {"logline": args}
    if tool == "mobile_run_task":
        return {"task": args}
    if tool == "reminder.create":
        when, at_phrase = _parse_when(args, now)
        title = _reminder_title(args, at_phrase)
        return {"title": title, "at": when.isoformat(timespec="minutes")} if when and title else {}
    if tool == "youtube_playback_request":
        return {"query": args}
    if tool == "browser_cloud_agent":
        return {"task": args}
    if tool == "browser_execute_task":
        return {"goal": args}
    if tool == "browser_navigate":
        return {"url": args}
    if tool == "computer_operator":
        if verb in ("click", "mouse"):
            m = re.search(r"\(?(\d+)[,\s]+(\d+)\)?", args)
            x = int(m.group(1)) if m else 0
            y = int(m.group(2)) if m else 0
            act = "click" if verb == "click" else "mouse_move"
            return {"action": act, "x": x, "y": y}
        elif verb == "screenshot":
            return {"action": "screenshot"}
        elif verb == "daemon":
            return {"action": "daemon_status"}
        return {"action": "open_application", "target": args}
    if tool == "customgpt_query":
        return {"query": args}
    return {}


def sanction_tools(
    text: str,
    *,
    now: datetime | None = None,
    known_subjects: Iterable[str] = (),
) -> ToolSanction:
    from .request_contract import interpret_request

    contract = interpret_request(text)
    # Keep established routing for other tool families; document/image authority
    # is evaluated per clause so one negation cannot erase another work order.
    special = bool(re.search(r'\b(?:pdf|docx|documents?|reports?|illustration|images?|pictures?)\b', text, re.I))
    if not special or SLASH_COMMAND.match(text):
        return _sanction_single(text, now=now, known_subjects=known_subjects)
    combined = ToolSanction(request_contract=contract.model_dump())
    for clause in contract.clauses:
        if clause.mode == 'cancel':
            combined.abort = True
            combined.allowed.clear()
            combined.parameters.clear()
            return combined
        if clause.mode != 'execute':
            continue
        result = _sanction_single(clause.text, now=now, known_subjects=known_subjects)
        combined.document_formats.update(set(clause.deliverables) & {'pdf', 'docx', 'pptx'})
        combined.allowed.update(result.allowed)
        combined.parameters.update(result.parameters)
        combined.resolved.update(result.resolved)
        # A requested illustration is an authorized asset of the report.
        if result.allowed & _DOCUMENT_FAMILY and re.search(r'\bwith\s+(?:an?\s+)?illustration\b', clause.text, re.I):
            combined.allowed.add('image_generate')
            combined.parameters['image_generate'] = {'prompt': clause.text, 'count': 1}
    return combined


def _extract_ultra_file_write(raw: str, match: re.Match[str]) -> dict[str, str]:
    """Extract target filename and body from explicit file-creation prompts."""
    filename = (match.group(1) or "").strip()
    after = raw[match.end():].strip()
    content = ""
    for pat in (
        r"(?is)^(?:with\s+(?:the\s+)?(?:content|contents|text|body)|containing|saying|that\s+says)\s*[:\-]?\s*(.+)$",
        r"(?is)\b(?:with\s+(?:the\s+)?(?:content|contents|text|body)|containing|saying|content)\s*[:=]?\s*(.+)$",
    ):
        cm = re.search(pat, after or raw)
        if cm:
            content = cm.group(1).strip()
            break
    if not content:
        q = re.search(r"""(?s)["']([^"']{2,})["']""", after or raw)
        if q:
            content = q.group(1)
    content = re.sub(r"(?i)\s+in\s+(?:the\s+|my\s+)?(?:workspace|exports)\s*$", "", content).strip()
    if len(content) >= 2 and content[0] == content[-1] and content[0] in {"'", '"', "`"}:
        content = content[1:-1]
    if not content:
        content = f"Created by HINAA Ultra: {filename}\n"
    return {"filename": filename, "content": content}


def _extract_video_create_params(raw: str) -> dict[str, Any]:
    """Parse duration, FPS, resolution, and prompt for local code-driven MP4 creation."""
    lowered = raw.lower()
    dur = 5
    dm = re.search(r"(?i)\b(\d{1,2})\s*(?:s|sec|secs|second|seconds)\b", raw)
    if dm:
        dur = max(1, min(30, int(dm.group(1))))
    fps = 24
    fm = re.search(r"(?i)\b(24|30|60)\s*fps\b", raw)
    if fm:
        fps = int(fm.group(1))
    width, height = (1080, 1920) if ("1080" in lowered or dur >= 20) else (540, 960)
    res_m = re.search(r"(\d{3,4})\s*[xX×]\s*(\d{3,4})", raw)
    if res_m:
        width, height = int(res_m.group(1)), int(res_m.group(2))
    overlay_mode = "green" if re.search(r"(?i)\bgreen\s*screen|chroma\s*key\b", raw) else ("black" if re.search(r"(?i)\bblack\s*screen|black\s*overlay\b", raw) else "full")
    return {
        "prompt": raw,
        "duration_seconds": dur,
        "fps": fps,
        "width": width,
        "height": height,
        "overlay_mode": overlay_mode,
    }


def _extract_code_animation_params(raw: str) -> dict[str, Any]:
    """Parse duration, FPS, resolution, palette, aspect, preview, and brief for code renders."""
    base = _extract_video_create_params(raw)
    lowered = raw.lower()
    preview = bool(re.search(r"(?i)\b(?:preview|draft|480p)\b", lowered))
    aspect = "16:9" if any(k in lowered for k in ("16:9", "landscape", "youtube", "widescreen")) else (
        "1:1" if any(k in lowered for k in ("1:1", "square")) else "9:16"
    )
    palette = None
    for pal_name in ("obsidian", "sakura", "cobalt", "violet", "emerald", "terracotta", "ivory", "coral", "slate", "mocha", "amber"):
        if re.search(rf"\b{pal_name}\b", lowered):
            palette = pal_name
            break
    audio_preset = "auto"
    if re.search(r"(?i)\b(?:no\s+beat|not\s+(?:that\s+)?[\w-]*beat|piano|melodic|lofi|emotional|romantic|anime|2d\s+animat\w*|dreamy|soft)\b", lowered):
        audio_preset = "melodic_piano"
    elif re.search(r"(?i)\b(?:strings|orchestral|symphon|film\s+score|cinematic)\b", lowered):
        audio_preset = "cinematic_strings"
    out: dict[str, Any] = {
        "title": raw[:120].strip(),
        "subtitle": "Playwright + FFmpeg Code Studio",
        "creative_brief": raw[:1500].strip(),
        "aspect": aspect,
        "duration_seconds": float(base["duration_seconds"]),
        "fps": int(base["fps"]),
        "width": int(base["width"]),
        "height": int(base["height"]),
        "preview": preview,
        "audio_preset": audio_preset,
    }
    if palette:
        out["palette"] = palette
    return out


def _sanction_single(
    text: str,
    *,
    now: datetime | None = None,
    known_subjects: Iterable[str] = (),
) -> ToolSanction:
    """Read the owner's words and return the only tools this turn may run."""
    raw = (text or "").strip()
    sanction = ToolSanction()
    if not raw:
        return sanction

    if ABORT.match(raw):
        sanction.abort = True
        return sanction

    if SLASH_COMMAND.match(raw):
        # He typed the verb the system would otherwise have to infer.
        sanction.explicit = True
        verb = re.match(r"^\s*/([\w-]+)", raw).group(1).casefold()
        mapping = {
            "image": "image_generate",
            "img": "image_generate",
            "draw": "image_generate",
            "generate": "image_generate",
            "pic": "image_search",
            "pics": "image_search",
            "search": "web_search",
            "web": "web_search",
            "google": "web_search",
            "research": "deep_research",
            "deep": "deep_research",
            "pdf": "document_generate",
            "doc": "document_generate",
            "site": "design_website",
            "website": "design_website",
            "webpage": "design_website",
            "landing": "design_website",
            "anime": "html_anime_generate",
            "htmlanime": "html_anime_generate",
            "mobile": "mobile_run_task",
            "android": "mobile_run_task",
            "phone": "mobile_run_task",
            "remind": "reminder.create",
            "play": "youtube_playback_request",
            "music": "youtube_playback_request",
            "song": "youtube_playback_request",
            "browse": "browser_navigate",
            "browser": "browser_execute_task",
            "cloudbrowser": "browser_cloud_agent",
            "browseruse": "browser_cloud_agent",
            "browser_use": "browser_cloud_agent",
            "app": "computer_operator",
            "open": "computer_operator",
            "click": "computer_operator",
            "mouse": "computer_operator",
            "screenshot": "computer_operator",
            "daemon": "computer_operator",
            "customgpt": "customgpt_query",
            "custom_gpt": "customgpt_query",
            "rag": "customgpt_query",
            "kb": "customgpt_query",
            "enterprise": "customgpt_query",
        }
        tool = mapping.get(verb)
        if tool in _DOCUMENT_FAMILY:
            _allow_document(sanction)
        elif tool == "youtube_playback_request":
            sanction.allowed.add("youtube_playback_request")
            sanction.allowed.add("computer_operator")
            typed_args = re.sub(r"^\s*/[\w-]+\s*", "", raw).strip()
            sanction.parameters["youtube_playback_request"] = {"query": typed_args or "music"}
            sanction.parameters["computer_operator"] = {"action": "youtube_play", "target": typed_args or "music"}
        elif tool:
            typed_args = re.sub(r"^\s*/[\w-]+\s*", "", raw).strip()
            _typed_lower = typed_args.casefold()
            if tool in {"image_generate", "image_search"}:
                if (
                    not _typed_lower
                    or re.match(r"^(?:no\b|don'?t\b|dont\b|stop\b|cancel\b|abort\b|never\b|why\b|what\b|who\b|hey\b|hi\b|hello\b)", _typed_lower)
                    or re.search(r"\b(?:no\s+images?|don'?t\s+need|dont\s+need|not\s+need|not\s+an\s+image|stop\s+generating|why\s+are\s+you|getting\s+that\s+tag|why\s+tag)\b", _typed_lower)
                ):
                    return sanction
            sanction.allowed.add(tool)
            sanction.parameters[tool] = _slash_parameters(
                tool, typed_args, now or datetime.now(), verb=verb
            )
        return sanction

    lowered = raw.casefold()
    if _CAPABILITY_INQUIRY.search(lowered):
        return sanction
    if re.search(r"\b(?:read|check|show|summari[sz]e)\s+(?:me\s+)?(?:my\s+|the\s+)?(?:outlook\s+)?(?:inbox|e-?mails?|mail)\b", lowered) and not META_FRAMING.search(lowered) and not _CAPABILITY_INQUIRY.search(lowered):
        sanction.allowed.add("read_outlook")
        sanction.parameters["read_outlook"] = {"limit": 10}
        return sanction

    has_image_noun = bool(re.search(rf"(?ix) \b{IMAGE_NOUNS} \b", lowered))
    generate_verb = bool(re.search(rf"(?ix) \b{GENERATE_VERBS} \b", lowered))
    fetch_verb = bool(re.search(rf"(?ix) \b{FETCH_VERBS} \b", lowered))
    wants = bool(re.search(r"(?i)\b(?:i\s+(?:want|need)|wanna|gimme|looking\s+for|chahiye|chahe)\b", lowered))

    reminder = _REMIND.search(lowered)
    if reminder:
        when, at_phrase = _parse_when(raw, now or datetime.now())
        title = _reminder_title(raw, at_phrase)
        if when is not None and title:
            sanction.allowed.add("reminder.create")
            sanction.parameters["reminder.create"] = {
                "title": title,
                "at": when.isoformat(timespec="minutes"),
            }
        return sanction

    if _DOCUMENT_ASK.search(lowered) or (_DOCUMENT.search(lowered) and (generate_verb or fetch_verb)):
        if not _DOCUMENT_META_COMPLAINT.search(lowered) and not _CAPABILITY_INQUIRY.search(lowered) and not ABORT.search(lowered):
            _allow_document(sanction)
        return sanction

    if _RESEARCH.search(lowered):
        sanction.allowed.add("deep_research")
        sanction.parameters["deep_research"] = {}
        return sanction

    if _WEBSITE.search(lowered) and not META_FRAMING.search(lowered):
        # Ahead of the image branch on purpose: "design" is in both vocabularies
        # and a page is the larger deliverable. His sentence is the brief itself --
        # the page is built from what he donates in it, or researched from the
        # subject the builder reads out of it -- so a brain that planned nothing
        # still owes him a page.
        sanction.allowed.add("design_website")
        sanction.parameters["design_website"] = {"brief": raw}
        # "…and open it in my editor / antigravity" — he wants the build AND the
        # workshop door opened, codex-style. The editor launch is a local-only
        # desktop action; the site itself is built and previewed by design_website.
        if re.search(
            r"(?i)\b(?:open|launch|start)\b[^.?!]*\b(?:editor|antigravity|vs\s*code|vscode|cursor|ide)\b",
            lowered,
        ):
            import os

            editor = os.environ.get("HINAA_PREFERRED_EDITOR", "antigravity")
            sanction.allowed.update(["computer_operator", "app_launch"])
            sanction.parameters["computer_operator"] = {
                "action": "open_application",
                "target": editor,
            }
        return sanction

    if (
        _CODE_ANIMATION_ASK.search(lowered)
        and not re.search(r"(?i)\b(?:bridal|gold\s+sparkle)\b", lowered)
        and not META_FRAMING.search(lowered)
        and not _CAPABILITY_INQUIRY.search(lowered)
        and not re.search(r"(?i)\b(?:veo|sora|runway|kling|pika|luma)\b", lowered)
    ):
        sanction.allowed.add("render_code_animation")
        sanction.parameters["render_code_animation"] = _extract_code_animation_params(raw)
        if _EDITKIT_ASK.search(lowered):
            sanction.allowed.update({
                "editkit_probe",
                "editkit_analyze",
                "editkit_validate_timeline",
                "editkit_render",
                "editkit_qc",
            })
        return sanction

    if _HTML_ANIME.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("html_anime_generate")
        sanction.parameters["html_anime_generate"] = {"logline": raw}
        return sanction

    if (
        _EDITKIT_ASK.search(lowered)
        and not META_FRAMING.search(lowered)
        and not _CAPABILITY_INQUIRY.search(lowered)
    ):
        sanction.allowed.update({
            "editkit_probe",
            "editkit_analyze",
            "editkit_validate_timeline",
            "editkit_render",
            "editkit_qc",
        })
        sanction.parameters["editkit_render"] = _extract_code_animation_params(raw)
        return sanction

    if (
        _VIDEO_CREATE_ASK.search(lowered)
        and not META_FRAMING.search(lowered)
        and not _CAPABILITY_INQUIRY.search(lowered)
        and not re.search(r"(?i)\b(?:veo|sora|runway|kling|pika|luma)\b", lowered)
    ):
        sanction.allowed.add("video_create")
        sanction.parameters["video_create"] = _extract_video_create_params(raw)
        return sanction

    if _MOTION_VIDEO.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("create_motion_video")
        first_line = raw.strip().splitlines()[0].strip() if raw.strip() else "Motion video"
        sanction.parameters["create_motion_video"] = {"title": first_line[:110].strip() or "Motion video"}
        return sanction

    if _FILE_LIST_ASK.search(lowered) and not META_FRAMING.search(lowered):
        sub = "exports" if "exports" in lowered else "."
        sanction.allowed.add("file_list")
        sanction.parameters["file_list"] = {"path": sub}
        return sanction

    srv_m = _SERVER_START_ASK.search(raw)
    if srv_m and not META_FRAMING.search(lowered) and not _CAPABILITY_INQUIRY.search(lowered):
        port_s = next((g for g in (srv_m.group(1), srv_m.group(2), srv_m.group(4)) if g), "4500")
        dir_path = (srv_m.group(3) or "").strip()
        if not dir_path:
            dm = re.search(r"(?i)\b(?:serving|serve|host)\s+(?:folder\s+|dir\s+|directory\s+)?([a-zA-Z0-9_\-/]+)\b", raw)
            dir_path = dm.group(1) if dm else "exports"
        sanction.allowed.add("server_start")
        sanction.parameters["server_start"] = {"port": int(port_s), "dir_path": dir_path}
        return sanction

    agent_m = _AGENT_SPAWN_ASK.search(raw)
    if agent_m and not META_FRAMING.search(lowered):
        sanction.allowed.add("agent_spawn")
        sanction.parameters["agent_spawn"] = {
            "name": agent_m.group(1).lower(),
            "task": agent_m.group(2).strip(),
        }
        return sanction

    shot_m = _SCREENSHOT_URL_ASK.search(raw)
    if shot_m and not META_FRAMING.search(lowered):
        shot_url = shot_m.group(1).rstrip(".,!?;)")
        if not shot_url.startswith("http"):
            shot_url = f"http://{shot_url}"
        sanction.allowed.add("browser_screenshot")
        sanction.parameters["browser_screenshot"] = {"url": shot_url}
        return sanction

    file_m = _ULTRA_FILE_WRITE_ASK.search(raw)
    if (
        file_m
        and not META_FRAMING.search(lowered)
        and not ABORT.search(lowered)
        and not re.search(r"(?i)\b(?:fix|patch|refactor|debug|repair)\b", lowered)
    ):
        sanction.allowed.add("ultra_file_write")
        sanction.parameters["ultra_file_write"] = _extract_ultra_file_write(raw, file_m)
        return sanction

    if _MOBILE_TASK.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("mobile_run_task")
        sanction.parameters["mobile_run_task"] = {"task": raw}
        return sanction

    if _CODE_WORK_ASK.search(lowered) and not ABORT.search(lowered):
        # "fix the bug in auth.py" / "create a snake game in snake.py" — the file
        # he named is the target, his sentence is the task, and the coding agent
        # does the patch-verify-repair loop instead of describing the fix.
        # META_FRAMING is deliberately NOT a guard here: "fix" is a complaint verb
        # when it points at Hina, but a concrete file path makes it a work order.
        path_match = _CODE_FILE_PATH.search(raw)
        if path_match:
            sanction.allowed.add("coding_agent")
            sanction.parameters["coding_agent"] = {
                "task": raw,
                "file_path": path_match.group(0).replace("\\", "/"),
            }
        return sanction

    if _CLEAN_ROOM_ASK.search(lowered) and not ABORT.search(lowered):
        sanction.allowed.add("clean_room_loop")
        return sanction

    if _VARIANT_ASK.search(lowered) and not META_FRAMING.search(lowered):
        # "same one but darker" is him pointing at the picture he picked. The
        # action is in his words; which asset and what prompt are in the state
        # our own router resolved before this gate ran, so its call is kept.
        sanction.allowed.add("image_generate")
        sanction.resolved.add("image_generate")
        return sanction

    _DIRECTIVE_GEN = re.compile(
        r"(?ix)^\s*(?:(?:hey\s+)?hinaa?[\s,]+)?(?:please\s+|pls\s+|kindly\s+)?(?:can\s+you\s+|could\s+you\s+)?"
        r"(?:just\s+|now\s+|go\s+(?:ahead\s+and\s+|and\s+(?:f(?:uck|ucking)\s+)?)?)?"
        r"(?:generate|generte|genrate|generat|gnr8|draw|paint|create|make)\s+"
        r"(?:it|this|that|what\s+you\s+can|whatever\s+you\s+can|something)\b"
    )
    if _DIRECTIVE_GEN.match(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("image_generate")
        sanction.parameters["image_generate"] = {
            "prompt": "it",
            "count": requested_count(raw),
        }
        sanction.resolved.add("image_generate")
        return sanction

    _ART_PROMPT_PASTE = re.compile(
        r"(?ix)\b(?:anime\s+style|manga\s+style|masterpiece|cinematic\s+lighting|dramatic\s+lighting|"
        r"8k\s+resolution|photorealistic|character\s+design|octane\s+render|unreal\s+engine|highly\s+detailed|ultra\s+detailed)\b"
    )
    if (
        _ART_PROMPT_PASTE.search(lowered)
        and not META_FRAMING.search(lowered)
        and not re.search(r"^(?:why|what|how|who|when|where|is|are|can)\b", lowered)
    ):
        sanction.allowed.add("image_generate")
        sanction.parameters["image_generate"] = {
            "prompt": raw,
            "count": requested_count(raw),
        }
        return sanction

    if _FOLDER_FS_ASK.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("computer_operator")
        sanction.parameters["computer_operator"] = {
            "action": "create_folder",
            "target": raw,
        }
        return sanction

    pure_visual = bool(re.search(rf"(?ix) \b{VISUAL_VERBS} \b", lowered))
    named_subject = (
        bool(_VISUAL_LEAD.match(lowered))
        and not _TEXT_DELIVERABLE.search(lowered)
        and not _FOLDER_FS_ASK.search(lowered)
        and _names_known_subject(lowered, known_subjects)
    )
    if ((has_image_noun and generate_verb) or pure_visual or named_subject) and not _FOLDER_FS_ASK.search(lowered):
        if not META_FRAMING.search(lowered) and not _CAPABILITY_INQUIRY.search(lowered):
            subject = extract_image_subject(raw)
            if subject:
                sanction.allowed.add("image_generate")
                sanction.parameters["image_generate"] = {
                    "prompt": subject,
                    "count": requested_count(raw),
                }
        return sanction

    if has_image_noun and (fetch_verb or wants) and not META_FRAMING.search(lowered):
        # That he wants existing images is decided here. Which words to search
        # them with is left to the media compiler, which reads the subject out of
        # the conversation rather than out of this one sentence.
        sanction.allowed.add("image_search")
        sanction.parameters["image_search"] = {}
        return sanction

    wants_upscale = bool(_FABRIC_UPSCALE.search(lowered))
    wants_relight = bool(_FABRIC_RELIGHT.search(lowered))
    if (wants_upscale or wants_relight) and not META_FRAMING.search(lowered):
        # These act on the image already in context, so naming the operation is
        # the whole request and no parameter has to be guessed from his prose.
        if wants_upscale:
            sanction.allowed.add("image_upscale")
            sanction.parameters["image_upscale"] = {}
        if wants_relight:
            sanction.allowed.add("image_relight")
            sanction.parameters["image_relight"] = {}
        return sanction

    if _MEDIA_ASK.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("youtube_playback_request")
        sanction.allowed.add("computer_operator")
        m = re.search(r"(?i)\b(?:play|put\s+on|listen\s+to|stream|hear|search|open\s+youtube\s+and\s+search)\s+(?:me\s+)?(?:some\s+)?(.+?)(?:\s+on\s+youtube|\s+on\s+spotify|[.!?]|$)", raw)
        query = m.group(1).strip() if m else raw
        query = re.sub(r"(?i)\b(?:open\s+youtube|on\s+youtube|on\s+spotify|and\s+search|search\s+for|search)\b", "", query).strip() or "trending"
        sanction.parameters["youtube_playback_request"] = {"query": query}
        sanction.parameters["computer_operator"] = {"action": "youtube_play", "target": query}
        return sanction

    _CUSTOMGPT_ASK = re.compile(
        r"(?i)\b(?:customgpt|custom\s*gpt|knowledge\s*base|enterprise\s*docs?|enterprise\s*knowledge|ask\s*(?:the\s*)?(?:customgpt|rag|knowledge\s*base)|query\s*(?:the\s*)?(?:customgpt|rag|kb))\b"
    )
    if (_CUSTOMGPT_ASK.search(lowered) or re.search(r"^(?:@customgpt|@rag|@kb)\b", lowered)) and not META_FRAMING.search(lowered):
        sanction.allowed.add("customgpt_query")
        clean_q = re.sub(r"(?i)^(?:@customgpt|@rag|@kb)\s*", "", raw)
        clean_q = re.sub(r"(?i)\b(?:ask|query|check|search|in|on|using|with)\s+(?:the\s+)?(?:customgpt|custom\s*gpt|rag|kb|knowledge\s*base)\b", "", clean_q).strip(" :?!,")
        sanction.parameters["customgpt_query"] = {"query": clean_q or raw}
        return sanction

    if _BROWSER_TASK_ASK.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.update([
            "browser_cloud_agent",
            "browser_execute_task",
            "browser_navigate",
            "browser_click",
            "browser_type",
            "browser_extract",
            "browser_scroll",
            "browser_press_key",
        ])
        if "scroll" in lowered:
            direction = "up" if "up" in lowered else "down"
            amount = 600
            amt_m = re.search(r"(\d+)\s*(?:px|pixels)?", lowered)
            if amt_m:
                try:
                    amount = int(amt_m.group(1))
                except ValueError:
                    amount = 600
            sanction.parameters["browser_scroll"] = {"direction": direction, "amount": amount}
        url_match = re.search(r"https?://[^\s]+|www\.[^\s]+|(?:[a-zA-Z0-9-]+\.)+(?:com|org|net|io|ai|co|app|dev|edu|gov)[^\s]*", raw, re.IGNORECASE)
        clean_url = url_match.group(0) if url_match else raw
        if clean_url.startswith("www."):
            clean_url = "https://" + clean_url
        elif not clean_url.startswith("http://") and not clean_url.startswith("https://") and ("." in clean_url):
            clean_url = "https://" + clean_url
        sanction.parameters["browser_navigate"] = {"url": clean_url}
        sanction.parameters["browser_execute_task"] = {"goal": raw}
        sanction.parameters["browser_cloud_agent"] = {
            "task": raw,
            "startUrl": clean_url if clean_url.startswith("http") else None,
        }
        return sanction

    if _WEB.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("web_search")
        sanction.parameters["web_search"] = {}
        return sanction

    if _UI_ASK.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("ui_control")
        sanction.parameters["ui_control"] = {}
        return sanction

    if _DESKTOP_GUI_ASK.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.add("computer_operator")
        if re.search(r"(?i)\b(?:screenshot|capture\s+(?:the\s+)?(?:screen|desktop)|screen\s*shot)\b", lowered):
            sanction.parameters["computer_operator"] = {"action": "screenshot"}
            return sanction

        if re.search(r"(?i)\b(?:desktop\s+daemon|daemon\s+status)\b", lowered):
            sanction.parameters["computer_operator"] = {"action": "daemon_status"}
            return sanction

        drag_matches = re.findall(r"\(?(\d+)[,\s]+(\d+)\)?", raw)
        if "drag" in lowered and len(drag_matches) >= 2:
            sanction.parameters["computer_operator"] = {
                "action": "drag",
                "start_x": int(drag_matches[0][0]),
                "start_y": int(drag_matches[0][1]),
                "end_x": int(drag_matches[1][0]),
                "end_y": int(drag_matches[1][1]),
            }
            return sanction

        coord_match = re.search(r"\(?(\d+)[,\s]+(\d+)\)?", raw)
        x = int(coord_match.group(1)) if coord_match else 0
        y = int(coord_match.group(2)) if coord_match else 0

        if re.search(r"(?i)\b(?:move|glide|position)\b", lowered):
            sanction.parameters["computer_operator"] = {"action": "mouse_move", "x": x, "y": y}
            return sanction

        if "double" in lowered:
            sanction.parameters["computer_operator"] = {"action": "double_click", "x": x, "y": y}
        elif "right" in lowered:
            sanction.parameters["computer_operator"] = {"action": "right_click", "x": x, "y": y}
        else:
            sanction.parameters["computer_operator"] = {"action": "click", "x": x, "y": y}
        return sanction

    terminal_match = _TERMINAL_CMD_ASK.search(raw)
    if terminal_match and not META_FRAMING.search(lowered):
        # "run python --version in the terminal" is a shell order, not an app
        # launch -- and the app-launch pattern below would otherwise swallow the
        # first word of the command as the program name. The command itself is
        # the parameter, quoted or bare, so the gate can file the call outright.
        command = next((g for g in terminal_match.groups() if g), "").strip()
        command = command.rstrip(".!?,;").strip()
        if len(command) >= 2 and command[0] == command[-1] and command[0] in {"'", '"', "`"}:
            command = command[1:-1].strip()
        command = re.sub(r"(?i)\s+(?:please|for\s+me|now)$", "", command).strip()
        if command:
            sanction.allowed.add("terminal_hands")
            sanction.parameters["terminal_hands"] = {"command": command}
            return sanction

    if _COMPUTER_APP_ASK.search(lowered) and not META_FRAMING.search(lowered):
        sanction.allowed.update(["computer_operator", "app_launch", "system_info"])
        if re.search(r"(?i)\b(?:pause|resume|next|skip|prev|previous|mute|volume)\b", lowered):
            media_cmd = "toggle"
            if "next" in lowered or "skip" in lowered:
                media_cmd = "next"
            elif "prev" in lowered:
                media_cmd = "prev"
            elif "pause" in lowered or "stop" in lowered:
                media_cmd = "pause"
            elif "play" in lowered or "resume" in lowered:
                media_cmd = "play"
            elif "mute" in lowered:
                media_cmd = "mute"
            sanction.parameters["computer_operator"] = {"action": "media_control", "target": media_cmd}
        else:
            app_match = re.search(r"\b(?:open|launch|start|run)\s+([a-zA-Z0-9_\-\.\s]+)", raw, re.IGNORECASE)
            app_target = app_match.group(1).strip() if app_match else raw
            trailing_fluff = r"(?i)\s+(?:on\s+my\s+(?:pc|computer|machine|laptop)|on\s+pc|on\s+desktop|in\s+my\s+pc|for\s+me|app|application|browser|software|program|please|now|window)$"
            while re.search(trailing_fluff, app_target):
                app_target = re.sub(trailing_fluff, "", app_target).strip()
            sanction.parameters["computer_operator"] = {"action": "open_application", "target": app_target}
        return sanction

    return sanction


def page_will_be_built(
    text: str,
    *,
    now: datetime | None = None,
    known_subjects: Iterable[str] = (),
) -> bool:
    """True when his own words commit this turn to building a page.

    ``turns:stream`` asks this before the brain speaks. A weak model answers a
    website request by typing the entire document into its reply, and the client
    paints that markup live for tens of seconds; when the same turn is already
    writing the real file to the workspace, the typed-out source is machinery his
    screen then has to recover from. The check mirrors the rule that files the
    call, so a turn that only asked to *see* markup keeps streaming it.
    """
    sanction = sanction_tools(text, now=now, known_subjects=known_subjects)
    if "design_website" not in sanction.allowed:
        return False
    authorized = sanction.parameters.get("design_website") or {}
    return all(authorized.get(key) for key in SELF_SPECIFIED["design_website"])


def anime_will_be_built(
    text: str,
    *,
    now: datetime | None = None,
    known_subjects: Iterable[str] = (),
) -> bool:
    """True when his own words commit this turn to generating an HTML anime animation."""
    sanction = sanction_tools(text, now=now, known_subjects=known_subjects)
    return "html_anime_generate" in sanction.allowed


def document_will_be_built(
    text: str,
    *,
    now: datetime | None = None,
    known_subjects: Iterable[str] = (),
) -> bool:
    """True when his own words commit this turn to building a PDF, document, or presentation.

    Similar to page_will_be_built, a model often answers a PDF or presentation
    request by typing out hundreds of lines of Python ReportLab or PPTX code
    into its response. When the backend is already rendering the real document
    artifact via pdf_generate or create_gamma_presentation, that code is machinery.
    """
    sanction = sanction_tools(text, now=now, known_subjects=known_subjects)
    return any(
        t in sanction.allowed
        for t in ("pdf_generate", "document_generate", "create_gamma_presentation")
    )


def gate_tool_requests(
    text: str,
    requests: Iterable[Any],
    *,
    now: datetime | None = None,
    known_subjects: Iterable[str] = (),
) -> tuple[list[Any], list[str], ToolSanction]:
    """Keep the calls the owner asked for, drop the ones a brain invented.

    Two calls the gate can specify completely out of his own words, so it opens
    for those as well as filtering: a reminder he set in a sentence the answering
    brain skimmed is still a reminder he asked for. Search tools are only filtered
    here because their query is compiled downstream from the whole conversation,
    and one guessed from a single sentence would be worse than the planned one.
    """
    planned = list(requests)
    sanction = sanction_tools(text, now=now, known_subjects=known_subjects)
    if sanction.abort:
        return [], [getattr(req, "toolName", "?") for req in planned], sanction

    kept: list[Any] = []
    dropped: list[str] = []
    for req in planned:
        name = getattr(req, "toolName", None)
        if name not in GATED_TOOLS:
            kept.append(req)
            continue
        if name not in sanction.allowed:
            dropped.append(name)
            continue
        def document_format(call):
            return 'pdf' if call.toolName == 'pdf_generate' else (call.parameters.get('format') or ('pptx' if call.toolName == 'create_gamma_presentation' else 'docx'))

        if name in _DOCUMENT_FAMILY and _any_kept(kept, _DOCUMENT_FAMILY) and (len(sanction.document_formats) <= 1 or any(document_format(call) == document_format(req) for call in kept if call.toolName in _DOCUMENT_FAMILY)):
            # Either builder answers the one ask. The action runs, so the extra
            # copy is skipped without telling him a request was refused.
            continue
        if name in sanction.resolved:
            if _already_kept(kept, name):
                continue
            if not _selects_asset(getattr(req, "parameters", None)):
                # Only the call our own router built knows which picture "the
                # same one" is. Unbound, there is nothing to draw.
                dropped.append(name)
                continue
            kept.append(req)
            continue
        authorized = {k: v for k, v in (sanction.parameters.get(name) or {}).items() if v}
        if name in SELF_SPECIFIED:
            if not all(key in authorized for key in SELF_SPECIFIED[name]):
                dropped.append(name)
                continue
            if _already_kept(kept, name):
                # One call carries the batch. The action still runs, so a second
                # planned copy is skipped rather than reported as refused.
                continue
        parameters = getattr(req, "parameters", None)
        if not isinstance(parameters, dict):
            parameters = {}
            req.parameters = parameters
        if name in SELF_SPECIFIED:
            # The subject of a picture and the moment of a reminder are the two
            # parameters a brain got by paraphrasing him. Both leave this module.
            parameters.update(authorized)
        else:
            # Searches keep whatever query the injector resolved, because the
            # media compiler knows more about the subject than these regexes do.
            for key, value in authorized.items():
                parameters.setdefault(key, value)
        kept.append(req)

    for name in sorted(sanction.allowed):
        if name in sanction.resolved:
            # Nothing to open: the subject was the asset the router bound, and
            # if it bound none there is no picture to generate.
            continue
        required = SELF_SPECIFIED.get(name)
        if not required or _already_kept(kept, name):
            continue
        authorized = {k: v for k, v in (sanction.parameters.get(name) or {}).items() if v}
        if not all(key in authorized for key in required):
            continue
        kept.append(
            ToolRequest(
                toolName=name,
                parameters=dict(authorized),
                reason="deterministic-intent",
            )
        )

    # Retain separately requested file formats rather than collapsing the whole
    # document family to one output. Reuse grounded content, never invent a body.
    document_calls = [call for call in kept if call.toolName in _DOCUMENT_FAMILY]
    if document_calls and len(sanction.document_formats) > 1:
        present = {document_format(call) for call in document_calls}
        for fmt in sorted(sanction.document_formats - present):
            parameters = dict(document_calls[0].parameters)
            parameters['format'] = fmt
            kept.append(ToolRequest(toolName='pdf_generate' if fmt == 'pdf' else 'document_generate', parameters=parameters, reason='requested-deliverable'))

    # Two different facts get conflated above: a call he never asked for, and a
    # planned copy the gate did not need because the same action already runs.
    # Only the first is a refusal he should be told about.
    kept_names = {getattr(req, "toolName", None) for req in kept}
    dropped = [name for name in dropped if name not in kept_names]
    return kept, dropped, sanction


# A reply that claims work which the gate just refused -- either as a promise or
# as a finished result -- is a lie the owner hears before anything fails to
# arrive, so the sentence goes with the tool.
PROMISE = re.compile(
    r"""(?ix)
    [^.!?]* \b (?: i'?ll | i\s+will | let\s+me | sure[,!]?\s+i | here\s*(?:are|'s) |
        generating | fetching | searching | sending | drawing | creating |
        on\s+it | give\s+me\s+a\s+sec | right\s+away ) \b
    [^.!?]* \b (?: image | pic | picture | photo | wallpaper | art | drawing |
        render | job | result | search | pdf | document | reminder | file ) s? \b
    [^.!?]* [.!?]?
    """
)

# A media search captions itself the moment the router files the call, so the
# past tense here reports work nobody did yet -- and after the gate refuses the
# call, work nobody will do. Measured live: "image generation is broken" answered
# "Found 6 relevant Generation Is Broken images." with no search running.
STALE_CLAIM = re.compile(
    r"""(?ix)
    [^.!?]* \b (?: found | located | retrieved | pulled | fetched | attached |
        gathered | यहाँ ) \b
    [^.!?]* \b (?: image | images | pic | pics | picture | photo | wallpaper |
        render | job | result | results | search | pdf | document | reminder | file |
        तस्वीर | तस्वीरें | चित्र ) \b
    [^.!?]* [.!?]?
    """
)

# One plain sentence per action that will not happen: no pet name, no emoji, no
# apology paragraph. He asked for the format because the alternative was her
# spending four lines explaining herself after doing nothing at all.
BLOCKED_NOTE = {
    "abort": "Stopped. Nothing new was started.",
    "image": "I did not start an image job because your message was not a request for one.",
    "search": "I did not search because your message was not a request to search.",
    "document": "I did not build a document because your message was not a request for one.",
    "website": "I did not build a website because your message was not a request for one.",
    "reminder": "I did not set a reminder because your message was not a request to set one.",
    # The opposite failure: he did ask, and the sentence named no subject to act
    # on, so telling him his message was not a request would be untrue.
    "unbound": "I don't have the picture you mean, so nothing was started.",
}

TOOL_KIND = {
    "image_generate": "image",
    "image_upscale": "image",
    "image_relight": "image",
    "image_search": "image",
    "web_search": "search",
    "web_answer": "search",
    "deep_research": "search",
    "document_generate": "document",
    "pdf_generate": "document",
    "design_website": "website",
    "reminder.create": "reminder",
}


def blocked_note(dropped: list[str], *, aborted: bool = False, unbound: bool = False) -> str:
    if aborted:
        return BLOCKED_NOTE["abort"]
    if unbound and dropped:
        return BLOCKED_NOTE["unbound"]
    for name in dropped:
        kind = TOOL_KIND.get(name)
        if kind:
            return BLOCKED_NOTE[kind]
    return "I did not run that because your message was not a request to run it."


# Deleting a promised sentence leaves its decoration behind. A stranded 🔥 reads
# as the tone he asked a blocked reply not to have, and a stranded ", " or "and"
# reads as a broken sentence.
ORPHAN_EMOJI = r"\U0001F300-\U0001FAFF☀-➿️"
ORPHAN_HEAD = rf"\s.,:;!\-\u2014\u2013\u2018\u2019\u201c\u201d{ORPHAN_EMOJI}"


def _close_gaps(text: str) -> str:
    cleaned = re.sub(r"[ \t]{2,}", " ", text)
    cleaned = re.sub(r"\s*\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(rf"^\s*(?:and\b|so\b|but\b)\s*|^[{ORPHAN_HEAD}]+", "", cleaned, flags=re.IGNORECASE)
    # Only emoji and whitespace go from the end. The sentence that survived ends
    # with its own full stop, and deleting it would be losing his answer.
    cleaned = re.sub(rf"[\s{ORPHAN_EMOJI}]+$", "", cleaned)
    return cleaned


# The mirror of a promise that will not happen: a denial of a tool this turn does
# run. Measured on the streamed path, her prompt said "Tools on this turn: none"
# while the injector filed the image job underneath it, so the bubble told him the
# feature was unavailable in the same turn that rendered a picture.
CAPABILITY_DENIAL = re.compile(
    r"""(?ix)
    [^.!?]*
    (?= [^.!?]* \b (?: tool | tools | feature | features | capabilit\w+ |
        model | models | generation | generator ) \b )
    (?= [^.!?]* \b (?:
          unavailable | not\s+available | isn'?t\s+available | not\s+enabled |
          not\s+support\w* | not\s+configur\w+ | isn'?t\s+configur\w+ |
          no \s+ (?:\w+\s+){0,3}? (?: tool | tools | feature | capabilit\w+ |
              model | models | image ) \s+ (?:\w+\s+){0,3}? (?: available |
              configured | enabled | supported | present | registered | set\s+up |
              on\s+this\s+turn ) |
          (?: don'?t | do\s+not | doesn'?t | does\s+not | haven'?t | have\s+no |
              has\s+no ) \s+ (?:\w+\s+){0,3}? (?: tool | tools | feature |
              capabilit\w+ | model | models | image | access ) |
          (?: can'?t | cannot | unable | not\s+able ) \s+ (?:\w+\s+){0,2}?
              (?: generate | create | draw | produce | fetch | search | access |
              edit ) |
          lack\w* | without\s+access
      ) \b )
    [^.!?]* [.!?]?
    """
)

# The same lie told without naming the thing that is missing. Anchored on her own
# subject so it cannot eat a sentence about him ("you can't generate a result
# from two words") and on the verbs this project's tools actually deliver.
SELF_INABILITY = re.compile(
    r"""(?ix)
    [^.!?]*
    \b (?: I\s+ (?:can'?t | cannot)
         | I (?:'m | ’m | \s+am) \s+ unable \s+ to ) \b
    \s+ (?:\w+\s+){0,2}?
    (?: generate | create | draw | render | produce | make ) \b
    [^.!?]* [.!?]?
    """
)

DENIAL_PATTERNS = (CAPABILITY_DENIAL, SELF_INABILITY)


def denies_capability(text: str) -> bool:
    """Whether any sentence claims a tool this turn is missing or switched off."""
    return any(pattern.search(text) for pattern in DENIAL_PATTERNS) if text else False


def strip_capability_denials(text: str) -> str:
    """Remove sentences that deny a tool this turn runs, keep whatever else answers him."""
    if not text:
        return text
    for pattern in DENIAL_PATTERNS:
        text = pattern.sub("", text)
    return _close_gaps(text)


def strip_stale_promises(text: str) -> str:
    """Remove sentences that claim a tool the gate refused to run, promised or done."""
    if not text:
        return text
    cleaned = PROMISE.sub("", text)
    cleaned = STALE_CLAIM.sub("", cleaned)
    return _close_gaps(cleaned)
