from django import forms

from .models import Role


class RoleForm(forms.ModelForm):
    class Meta:
        model = Role
        fields = ('name', 'description', 'is_active')
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control form-control-sm rounded-2',
                'placeholder': 'e.g. Accountant',
            }),
            'description': forms.TextInput(attrs={
                'class': 'form-control form-control-sm rounded-2',
                'placeholder': 'What does this role do?',
            }),
        }
        error_messages = {
            'name': {
                'unique': 'A role with this name already exists.',
                'required': 'Enter a role name.',
            },
        }
