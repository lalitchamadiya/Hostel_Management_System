from django import forms
from django.utils import timezone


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
