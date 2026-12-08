"""Values every template can use."""

from django.conf import settings

from .forms import REVIEW_MAX_LENGTH
from .models import Profile


def site_theme(request):
    """The signed-in reader's colour theme (for <html data-theme="...">) and the
    address of their profile picture (for the avatar in the nav).
    Both come from one small query; both are empty for the default look, for
    readers without a picture, and for visitors who aren't logged in."""
    theme, avatar_url = "", ""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        row = Profile.objects.filter(user=user).values_list("theme", "avatar").first()
        if row:
            theme = row[0] or ""
            if row[1]:
                avatar_url = settings.MEDIA_URL + row[1]
    if theme == Profile.Theme.DEFAULT:
        theme = ""
    return {
        "site_theme": theme,
        "my_avatar_url": avatar_url,
        # the review limit, for maxlength on the review boxes (kept in one place: forms.py)
        "review_max_length": REVIEW_MAX_LENGTH,
    }
