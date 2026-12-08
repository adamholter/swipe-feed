"""Judged label schema. One source of truth for the labeler prompts and the catalog's field list.
Each field: (key, type, allowed values or range, description). type: enum | multi | int | bool | text.

Nothing here is about one niche. The topic list and the list of subjects (who or what posts are about) come from
config.json "topics" and "subjects", so the same schema works for cooking, finance, fitness or anything else.
"""
from config import C

def _vals(key, extra):
    vs = [str(v).strip().lower().replace(' ', '_') for v in C.get(key) or []]
    return [v for v in vs if v] + [e for e in extra if e not in vs]

TOPICS = _vals('topics', ['other'])
SUBJECTS = _vals('subjects', ['other', 'none'])

POST_FIELDS = [
    # ---- format and visual
    ('format', 'enum', ['chart', 'table', 'tier_list', 'screenshot_ui', 'screenshot_post', 'screenshot_doc', 'meme_image', 'photo', 'product_shot', 'diagram',
                        'hand_drawn', 'text_image', 'side_by_side', 'video_demo', 'talking_head', 'animation_explainer', 'screen_recording', 'none'],
     'the main form of the visual (none = text-only post with no media or quoted media)'),
    ('chart_type', 'enum', ['none', 'bar', 'grouped_bar', 'stacked_bar', 'line', 'scatter', 'slope', 'unit_grid', 'calendar', 'map', 'race', 'leaderboard_table',
                            'radar', 'gauge', 'timeline', 'flow', 'bubble', 'pie', 'other'], 'chart family if any'),
    ('visual_source', 'enum', ['own_made', 'own_photo', 'official', 'third_party', 'other_post', 'meme_template', 'ai_generated', 'stock', 'none'], 'who made the visual'),
    ('style_house', 'enum', ['clean_minimal', 'native_app_ui', 'plain_default_chart', 'hand_drawn', 'meme', 'cinematic', 'branded_template', 'other', 'none'], 'visual styling family'),
    ('theme', 'enum', ['light', 'dark', 'mixed', 'photo', 'none'], 'background theme'),
    ('palette_desc', 'text', None, 'palette in under 8 words, e.g. "white, terracotta and black"'),
    ('logos', 'bool', None, 'brand logos visible'),
    ('faces', 'bool', None, 'human or character face visible'),
    ('n_marks', 'int', [0, 200], 'count of data marks or items being compared (bars, dots, rows, panels); 0 if not a chart or list'),
    ('n_entities', 'int', [0, 100], 'number of products, people or things compared'),
    ('focal_point', 'int', [0, 5], '5 = one obvious element carries the point; 0 = nothing stands out'),
    ('thumbnail_read', 'int', [0, 5], '5 = point readable at 300 px phone thumbnail; 0 = need to zoom'),
    ('text_size', 'enum', ['none', 'tiny', 'small', 'medium', 'large', 'huge'], 'typical text size in the visual at phone width'),
    ('text_amount', 'enum', ['none', 'few_words', 'labels', 'paragraph', 'dense'], 'how much text is in the visual'),
    ('clutter', 'int', [0, 5], '5 = very busy'),
    ('annotations', 'multi', ['none', 'arrows', 'highlight', 'circle', 'callout_label', 'direct_labels', 'strikethrough', 'multiplier_label', 'emoji', 'red_x',
                              'reference_line', 'footer_source', 'title', 'subtitle', 'legend'], 'annotation devices present'),
    ('title_in_graphic', 'bool', None, 'the graphic carries its own headline or title'),
    ('visual_metaphor', 'enum', ['none', 'physical_model', 'object_costume', 'game_ui', 'everyday_scene', 'meme_reference', 'other'],
     'is the information dressed as something else (a race, a receipt, a scoreboard)?'),
    ('visual_humor', 'int', [0, 5], 'how funny the visual itself is'),
    ('reveal', 'enum', ['none', 'zoom_out', 'flip', 'build_up', 'twist', 'race', 'transform', 'count_up'], 'video or animation payoff type'),
    ('distinctive', 'int', [0, 5], '5 = looks like nothing else on X; 0 = generic template'),
    ('standalone', 'int', [0, 5], '5 = visual makes the point without the caption'),
    ('aesthetic', 'int', [0, 5], 'polish and beauty'),
    ('scroll_stop', 'int', [0, 5], 'would a stranger stop scrolling, muted'),
    ('visual_summary', 'text', None, 'what the visual shows, one sentence'),
    # ---- caption
    ('hook', 'enum', ['claim', 'question', 'joke', 'announcement', 'observation', 'reaction', 'greentext', 'meme_caption', 'hot_take', 'list', 'personal', 'callout',
                      'how_to', 'other'], 'opening move of the caption'),
    ('tone', 'enum', ['serious', 'deadpan', 'playful', 'sarcastic', 'outraged', 'excited', 'self_deprecating', 'teasing', 'warm'], 'caption tone'),
    ('humor', 'int', [0, 5], 'how humorous the post is meant to be'),
    ('controversy', 'int', [0, 5], 'invites disagreement or takes a side'),
    ('claim_strength', 'int', [0, 5], '5 = bold definite claim'),
    ('specific_number', 'bool', None, 'caption contains a concrete number or multiplier'),
    ('curiosity_gap', 'int', [0, 5], 'makes you need to look at the media'),
    ('insider_level', 'int', [0, 5], '0 = anyone gets it; 5 = needs deep insider context in this niche'),
    ('audience', 'enum', ['general', 'newcomers', 'enthusiasts', 'insiders', 'professionals'], 'who it is for'),
    ('news_peg', 'enum', ['none', 'today', 'recent_news', 'ongoing_discourse', 'evergreen'], 'tied to news?'),
    ('caption_visual_relation', 'enum', ['headline', 'adds_joke', 'adds_context', 'redundant', 'question', 'unrelated', 'no_media'], 'how caption relates to the visual'),
    ('caption_has_evidence', 'bool', None, 'caption restates numbers already in the visual'),
    ('valence', 'enum', ['positive', 'negative', 'mixed', 'neutral'], 'emotional valence'),
    ('target', 'multi', SUBJECTS, 'who or what the post is about'),
    ('stance', 'enum', ['praise', 'criticism', 'mockery', 'neutral', 'mixed'], 'stance toward the main subject'),
    ('underdog', 'bool', None, 'a leader is shown losing or a giant is humbled'),
    # ---- topic
    ('topic', 'enum', TOPICS, 'main topic'),
    ('data_source', 'enum', ['own_experiment', 'own_data', 'official_announcement', 'public_ranking', 'paper_or_report', 'screenshot_of_post', 'none'], 'where the information comes from'),
    ('entities', 'text', None, 'products, people or things named or shown, comma separated'),
    ('takeaway', 'text', None, 'the point a reader leaves with, one sentence'),
]

REPLY_FIELDS = [
    ('kind', 'enum', ['agree', 'disagree', 'correction', 'question', 'joke', 'praise', 'insult', 'adds_info', 'confused', 'spam_bot', 'tag_friend', 'other']),
    ('sentiment', 'int', [-2, 2]),
    ('on_topic', 'bool', None),
]

def prompt_spec(fields):
    lines = []
    for f in fields:
        key, typ, vals, desc = (f + (None,) * 4)[:4]
        if typ == 'enum': v = 'one of ' + '|'.join(vals)
        elif typ == 'multi': v = 'list from ' + '|'.join(vals)
        elif typ == 'int': v = f'integer {vals[0]}..{vals[1]}'
        elif typ == 'bool': v = 'true|false'
        else: v = 'string'
        lines.append(f'- {key}: {v}' + (f'. {desc}' if desc else ''))
    return '\n'.join(lines)

# Second pass: attributes that breakout-vs-twin notes keep naming (claim specificity, context needed, reader stakes, time to payoff, visible evidence).
POST_FIELDS_V2 = [
    ('claim_specificity', 'int', [0, 5], '5 = one checkable claim naming exact things or numbers; 0 = vague, or shorthand that needs context'),
    ('context_needed', 'int', [0, 5], '5 = meaningless without earlier posts, the thread or insider lore; 0 = a stranger gets it'),
    ('reader_stakes', 'int', [0, 5], '5 = changes what the reader should buy, use, do or believe today; 0 = trivia with no consequence for them'),
    ('novelty', 'int', [0, 5], '5 = a fact or framing almost nobody had seen when it was posted; 0 = restates what everyone knew'),
    ('time_to_payoff', 'enum', ['instant', 'few_seconds', 'needs_reading', 'needs_click', 'no_payoff'], 'how fast the point lands after looking at the post'),
    ('evidence_visible', 'enum', ['proof_in_media', 'partial', 'claim_only', 'no_claim'], "is the proof of the caption's claim visible in the media itself"),
    ('comparison_type', 'enum', ['none', 'head_to_head', 'many_ranked', 'before_after', 'self_vs_claim', 'vs_everyday_object', 'expectation_vs_reality'], 'what is being compared'),
    ('emotion', 'enum', ['amusement', 'surprise', 'outrage', 'schadenfreude', 'awe', 'curiosity', 'validation', 'anxiety', 'none'], 'the main feeling it triggers'),
    ('reply_bait', 'int', [0, 5], '5 = practically demands a reply (question, prediction, provocation, something to correct)'),
    ('save_value', 'int', [0, 5], '5 = a reference people bookmark to use later'),
    ('share_identity', 'int', [0, 5], '5 = reposting it says something about the reposter (taste, tribe, in-joke)'),
    ('subject_fame', 'int', [0, 5], '5 = about the most-watched names in the niche that week; 0 = an obscure subject'),
    ('villain', 'enum', ['none'] + [s for s in SUBJECTS if s not in ('none', 'self')] + (['other'] if 'other' not in SUBJECTS else []), 'who or what the post makes look bad'),
    ('hero', 'enum', ['none'] + [s for s in SUBJECTS if s != 'none'], 'who or what it makes look good'),
    ('first_frame_hook', 'int', [0, 5], 'image or video: 5 = the first frame already shows the surprising thing; 0 = first frame is setup, blank or no media'),
    ('caption_role', 'enum', ['verdict', 'setup_for_visual', 'punchline', 'question', 'label_only', 'explanation', 'story'], 'the job the caption does'),
    ('caption_voice', 'enum', ['casual', 'plain', 'formal', 'meme_speak', 'technical'], 'voice of the caption'),
    ('meme_format', 'bool', None, 'uses a known meme format or template (greentext, tier list, a running gag)'),
    ('real_artifact', 'enum', ['none', 'own_test_output', 'real_screenshot', 'real_photo', 'official_chart', 'own_chart', 'product_itself'], 'the real thing shown, if any'),
    ('effort_visible', 'int', [0, 5], '5 = obviously took real work or an experiment; 0 = a quick thought'),
    ('takes_side', 'bool', None, 'takes a side in an argument people were already having'),
    ('predicts_or_leaks', 'bool', None, 'a prediction, rumour, leak or early access'),
]

# What the visual is, derived from format (one rater). Shown as q_kind in the UI.
KIND_OF_FORMAT = {'chart': 'chart', 'animation_explainer': 'chart', 'table': 'chart', 'tier_list': 'tier_list', 'screenshot_ui': 'screenshot', 'screenshot_post': 'screenshot',
                  'screenshot_doc': 'screenshot', 'video_demo': 'demo', 'screen_recording': 'demo', 'talking_head': 'talking_head', 'meme_image': 'meme_photo',
                  'photo': 'meme_photo', 'product_shot': 'product', 'diagram': 'diagram_drawing', 'hand_drawn': 'diagram_drawing', 'text_image': 'text_image',
                  'side_by_side': 'comparison'}
