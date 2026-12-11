from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import PasswordChangeForm, UserCreationForm

from .avatars import make_avatar
from .models import Report, UserBook


class ShelfForm(forms.ModelForm):
    """The controls on the book card: shelf status, dates, rating and heart.
    Saved instantly (in the background) whenever one of them changes."""

    class Meta:
        model = UserBook
        fields = ["status", "date_started", "date_finished", "pages", "rating", "favorite"]
        error_messages = {
            "pages": {
                "invalid": "Pages must be a whole number.",
                "min_value": "Pages must be at least 1.",
                "max_value": "That's more pages than any book has. Check the number.",
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # "Add to shelf" (empty) is allowed: the view decides what it means.
        self.fields["status"].required = False

    def clean(self):
        cleaned = super().clean()
        started, finished = cleaned.get("date_started"), cleaned.get("date_finished")
        if started and finished and finished < started:
            self.add_error("date_finished", "The finish date can't be before the start date.")
        return cleaned


REVIEW_MAX_LENGTH = 3000   # characters; the textareas carry the same number as maxlength


def clean_review(text):
    """Tidy a review and check its length. Browsers send each line break as two
    characters (\\r\\n) but count it as one for maxlength, so line breaks are
    turned into a single \\n before counting; otherwise a review the browser
    allowed could be refused here."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) > REVIEW_MAX_LENGTH:
        raise forms.ValidationError(
            f"Reviews can be up to {REVIEW_MAX_LENGTH} characters (this one has {len(text)})."
        )
    return text


class ReviewForm(ShelfForm):
    """Everything on the card plus the review text: used by the "Save review" button."""

    class Meta(ShelfForm.Meta):
        fields = ShelfForm.Meta.fields + ["review_text"]

    def clean_review_text(self):
        return clean_review(self.cleaned_data.get("review_text"))


class RegisterForm(UserCreationForm):
    """Create account: email (for password resets later), username, password twice.
    Django's password rules from settings apply (8+ characters, not too common...)."""

    email = forms.EmailField(max_length=254)

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ["email", "username"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class AccountForm(forms.ModelForm):
    """Edit profile: change email and username (both stay unique, like on sign-up)."""

    email = forms.EmailField(max_length=254)

    class Meta:
        model = get_user_model()
        fields = ["email", "username"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        taken = get_user_model().objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class AvatarForm(forms.Form):
    """Edit profile -> "Change profile pic". A plain file field: the checking and
    resizing is done by make_avatar(), so cleaned_data["avatar"] is already the
    finished 256x256 WebP, ready to save."""

    avatar = forms.FileField(error_messages={"required": "Please choose a picture first."})

    def clean_avatar(self):
        return make_avatar(self.cleaned_data["avatar"])


def password_is_right(request, user, password):
    """Check the logged-in user's password *through the login system* (authenticate)
    rather than user.check_password(), so django-axes counts wrong guesses here too.
    After 5 wrong ones the username + IP is locked out for 15 minutes and the
    middleware shows the "Too many attempts" page instead of the form."""
    return authenticate(request, username=user.get_username(), password=password) is not None


class CheckedPasswordChangeForm(PasswordChangeForm):
    """Django's change-password form, with the "current password" check counted by axes."""

    def __init__(self, user, *args, request=None, **kwargs):
        self.request = request
        super().__init__(user, *args, **kwargs)

    def clean_old_password(self):
        old_password = self.cleaned_data["old_password"]
        if not password_is_right(self.request, self.user, old_password):
            raise forms.ValidationError(self.error_messages["password_incorrect"], code="password_incorrect")
        return old_password


class DeleteAccountForm(forms.Form):
    """Deleting the account asks for the password, so it can't happen by accident."""

    password = forms.CharField(widget=forms.PasswordInput)

    def __init__(self, user, *args, request=None, **kwargs):
        self.user = user
        self.request = request
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not password_is_right(self.request, self.user, password):
            raise forms.ValidationError("That password isn't right.")
        return password


class ReportForm(forms.ModelForm):
    """The Feedback page. The user and browser are added by the view, not the form."""

    # Declared here rather than taken from the model so the length check runs after
    # line breaks are counted as one character (see clean_review); the model's own
    # max_length would count \r\n as two and refuse a message the browser allowed.
    message = forms.CharField(widget=forms.Textarea)

    class Meta:
        model = Report
        fields = ["kind", "message", "page_url"]

    def clean_message(self):
        text = (self.cleaned_data.get("message") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            raise forms.ValidationError("Write a few words first.")
        limit = Report.MESSAGE_MAX_LENGTH
        if len(text) > limit:
            raise forms.ValidationError(f"Reports can be up to {limit} characters (this one has {len(text)}).")
        return text

    def clean(self):
        cleaned = super().clean()
        # "Which page?" is hidden unless the report is a bug, so drop whatever it held
        if cleaned.get("kind") != Report.Kind.BUG:
            cleaned["page_url"] = ""
            self.errors.pop("page_url", None)
        return cleaned
