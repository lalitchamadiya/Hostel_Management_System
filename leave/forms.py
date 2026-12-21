from django import forms
from django.db import transaction
from django.utils import timezone

from student.models import Student
from .models import HostelLeave


class LeaveRequestForm(forms.Form):
    leave_date = forms.DateField(label='Leave date', widget=forms.DateInput(attrs={'type': 'date'}))
    return_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    start_time = forms.TimeField(label='Departure time', widget=forms.TimeInput(attrs={'type': 'time'}))
    end_time = forms.TimeField(label='Return time', widget=forms.TimeInput(attrs={'type': 'time'}))
    destination = forms.CharField(max_length=255)
    transport_mode = forms.CharField(max_length=100)
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}))
    remarks = forms.CharField(label='Remarks (optional)', required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('label_suffix', '')
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        for name in ('leave_date', 'return_date'):
            self.fields[name].widget.attrs['min'] = timezone.localdate().isoformat()

    def clean(self):
        data = super().clean()
        start, end = data.get('leave_date'), data.get('return_date')
        if start and start < timezone.localdate():
            self.add_error('leave_date', 'Choose today or a future date.')
        if start and end:
            if end < start:
                self.add_error('return_date', 'Return cannot be before departure.')
            elif end == start and data.get('start_time') and data.get('end_time'):
                if data['end_time'] <= data['start_time']:
                    self.add_error('end_time', 'Choose a time after departure for a same-day return.')
        return data

    @classmethod
    def for_leave(cls, leave, data=None):
        return cls(data, initial={
            'leave_date': leave.leave_from, 'return_date': leave.leave_to,
            'start_time': leave.start_time, 'end_time': leave.end_time,
            'destination': leave.destination, 'transport_mode': leave.transport_mode,
            'reason': leave.reason, 'remarks': leave.remarks,
        })

    def values(self):
        data = self.cleaned_data.copy()
        start, end = data.pop('leave_date'), data.pop('return_date')
        return dict(data, leave_from=start, leave_to=end, total_days=max(1, (end - start).days))

    @transaction.atomic
    def submit(self, student):
        # Both staff and self-service submissions serialize on the same student.
        Student.objects.select_for_update().get(pk=student.pk)
        if HostelLeave.objects.filter(student=student, status__in=['pending', 'approved']).exists():
            self.add_error(None, 'This student already has an open request.')
            return None
        return HostelLeave.objects.create(student=student, **self.values())
