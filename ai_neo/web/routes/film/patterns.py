"""Paths specific to the Film Studio workspace and media viewer."""

import re
from ai_neo.web.patterns import ID

FILM_FILE = re.compile(fr"/companies/({ID})/film/(imports/({ID})/preview\.webp|takes/({ID})\.mp4|srt/({ID})\.srt)")
FILM_JOB_PREVIEW = re.compile(fr"/companies/({ID})/film/jobs/({ID})/preview\.webp")
FILM_REVIEW_JOB = re.compile(fr"/companies/({ID})/film/jobs/({ID})")
FILM_PAGE = re.compile(fr"/companies/({ID})/film")
FILM_SCRIPT = re.compile(fr"/companies/({ID})/film/script\.json")
FILM_RENDER_SRT = re.compile(fr"/companies/({ID})/film/render-srt")
FILM_SAVED_SRT = re.compile(fr"/companies/({ID})/film/srt/saved/({ID})\.srt")
FILM_EPISODE_REVIEW = re.compile(fr"/companies/({ID})/film/episodes/({ID})")
