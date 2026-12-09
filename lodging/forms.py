from django import forms
from .models import Bed, Employee, Stay


class ShiftUploadForm(forms.Form):
    file = forms.FileField(
        label="Excel-файл вахты",
        widget=forms.ClearableFileInput(attrs={"accept": ".xlsx"}),
    )

    def clean_file(self):
        file = self.cleaned_data["file"]
        if not file.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("Загрузите файл Excel в формате .xlsx.")
        return file


class ManualStayForm(forms.ModelForm):
    class Meta:
        model = Stay
        fields = ("employee", "bed", "check_in", "check_out")
        widgets = {
            "check_in": forms.DateInput(attrs={"type": "date"}),
            "check_out": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "employee": "Сотрудник",
            "bed": "Койко-место",
            "check_in": "Дата заезда",
            "check_out": "Дата выезда",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = Employee.objects.select_related("camp").order_by("full_name")
        self.fields["bed"].queryset = Bed.objects.select_related(
            "room__building__camp"
        ).filter(room__status="ACTIVE").order_by(
            "room__building__camp__name", "room__building__code", "room__number", "code"
        )

    def clean(self):
        cleaned = super().clean()
        employee = cleaned.get("employee")
        bed = cleaned.get("bed")
        check_in = cleaned.get("check_in")
        check_out = cleaned.get("check_out")
        if not all((employee, bed, check_in, check_out)):
            return cleaned
        if check_out <= check_in:
            self.add_error("check_out", "Дата выезда должна быть позже даты заезда.")
            return cleaned

        room = bed.room
        if room.status != "ACTIVE":
            self.add_error("bed", "Нельзя заселить сотрудника в комнату на ремонте.")
        if room.building.camp_id != employee.camp_id:
            self.add_error("bed", "Койко-место находится не в лагере сотрудника.")
        if employee.gender == "F" and not room.is_female_floor:
            self.add_error("bed", "Для сотрудницы выберите комнату на женском этаже.")
        if employee.gender == "M" and room.is_female_floor:
            self.add_error("bed", "Эта комната предназначена для женского этажа.")

        overlaps_bed = Stay.objects.filter(
            bed=bed, check_in__lt=check_out, check_out__gt=check_in
        ).exists()
        if overlaps_bed:
            self.add_error("bed", "На этом койко-месте уже есть проживание на выбранные даты.")
        overlaps_room_shift = Stay.objects.filter(
            bed__room=room,
            check_in__lt=check_out,
            check_out__gt=check_in,
            employee__shift_type=employee.shift_type,
        ).exclude(employee=employee).exists()
        if overlaps_room_shift:
            self.add_error("bed", "В комнате уже проживает сотрудник той же смены на эти даты.")
        overlaps_employee = Stay.objects.filter(
            employee=employee, check_in__lt=check_out, check_out__gt=check_in
        ).exists()
        if overlaps_employee:
            self.add_error("employee", "У сотрудника уже есть проживание на выбранные даты.")
        return cleaned
