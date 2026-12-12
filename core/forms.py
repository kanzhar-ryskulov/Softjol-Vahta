from django import forms


class CSVImportForm(forms.Form):
    file = forms.FileField(
        label="CSV-файл",
        help_text="CSV, разделитель — точка с запятой или запятая.",
        widget=forms.FileInput(attrs={"accept": ".csv,text/csv"}),
    )
    schedule_file = forms.FileField(
        label="CSV расписания",
        required=False,
        help_text="Выберите второй файл: дни недели и время занятий.",
        widget=forms.FileInput(attrs={"accept": ".csv,text/csv"}),
    )

    def __init__(self, *args, sports=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.sports = sports
        self.fields["file"].label = "CSV спортивных объектов" if sports else "CSV-файл"
        self.fields["schedule_file"].required = sports
        if not sports:
            self.fields.pop("schedule_file")

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if not uploaded.name.lower().endswith(".csv"):
            raise forms.ValidationError("Выберите файл с расширением .csv.")
        return uploaded

    def clean_schedule_file(self):
        uploaded = self.cleaned_data.get("schedule_file")
        if uploaded and not uploaded.name.lower().endswith(".csv"):
            raise forms.ValidationError("Выберите файл с расширением .csv.")
        return uploaded
