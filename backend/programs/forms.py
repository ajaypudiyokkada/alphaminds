from django import forms

from .services import mtq_summary as ms
from .services.summary_workflow import CYCLE_KEYS, N_FOCUS, N_ITEMS, N_STRENGTHS, initial_from

INPUT = ("w-full rounded-xl border border-am-border bg-am-alt px-3 py-2 text-sm text-[#e0e1ec] placeholder-am-dim "
         "focus:outline-none focus:ring-2 focus:ring-am-cyan")


def _factor_choices():
    F = ms.library()["factors"]
    return [("", "Not linked to a factor")] + [(f, F[f]["label"]) for f in ms.FACTORS]


class SummaryEditForm(forms.Form):
    """Every editable line of a summary draft. Empty rows are dropped. The scores cannot be edited here."""

    overall_line = forms.CharField(label="Overall line", widget=forms.Textarea(attrs={"rows": 3}), required=False, max_length=600)
    meaning_2 = forms.CharField(label="What this means: second point", widget=forms.Textarea(attrs={"rows": 2}), required=False, max_length=300)
    meaning_3 = forms.CharField(label="What this means: third point", widget=forms.Textarea(attrs={"rows": 2}), required=False, max_length=300)
    coach_notes = forms.CharField(label="Coach notes (internal, not printed)", widget=forms.Textarea(attrs={"rows": 6}), required=False)

    def __init__(self, *args, summary=None, read_only=False, **kwargs):
        super().__init__(*args, **kwargs)
        choices = _factor_choices()
        for k, label in (("top", "Top word (between Control and Commitment)"), ("right", "Right word (between Commitment and Challenge)"),
                         ("bottom", "Bottom word (between Challenge and Confidence)"), ("left", "Left word (between Confidence and Control)")):
            self.fields[f"word_{k}"] = forms.CharField(label=label, required=False, max_length=20)
        for i in range(1, N_STRENGTHS + 1):
            self.fields[f"s{i}_factor"] = forms.ChoiceField(label=f"Strength {i}: factor", choices=choices, required=False)
            self.fields[f"s{i}_title"] = forms.CharField(label=f"Strength {i}: title", required=False, max_length=80)
            self.fields[f"s{i}_line"] = forms.CharField(label=f"Strength {i}: one line", required=False, max_length=160)
        for i in range(1, N_FOCUS + 1):
            self.fields[f"d{i}_factor"] = forms.ChoiceField(label=f"Area to focus {i}: factor", choices=choices, required=False)
            self.fields[f"d{i}_title"] = forms.CharField(label=f"Area to focus {i}: title", required=False, max_length=80)
            self.fields[f"d{i}_bullets"] = forms.CharField(label=f"Area to focus {i}: actions (one per line, up to 4)",
                                                           widget=forms.Textarea(attrs={"rows": 4}), required=False)
        for i in range(1, N_ITEMS + 1):
            self.fields[f"h{i}_title"] = forms.CharField(label=f"Inhibitor {i}: title", required=False, max_length=80)
            self.fields[f"h{i}_line"] = forms.CharField(label=f"Inhibitor {i}: line", required=False, max_length=160)
            self.fields[f"t{i}_title"] = forms.CharField(label=f"Trigger {i}: title", required=False, max_length=80)
            self.fields[f"t{i}_line"] = forms.CharField(label=f"Trigger {i}: line", required=False, max_length=160)
        for k, label in zip(CYCLE_KEYS, ("Thoughts", "Emotions", "Physical responses", "Behaviour")):
            self.fields[f"c_{k}"] = forms.CharField(label=f"{label} (one per line)", widget=forms.Textarea(attrs={"rows": 3}), required=False)
        for f in self.fields.values():
            f.widget.attrs["class"] = INPUT
            if read_only:
                f.widget.attrs["disabled"] = True
        if summary is not None and not self.is_bound:
            self.initial = initial_from(summary)

    def clean(self):
        data = super().clean()
        if not (data.get("overall_line") or "").strip():
            self.add_error("overall_line", "Write the overall line (it opens the 'What this means' box).")
        return data
