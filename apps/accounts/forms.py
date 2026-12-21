"""Django forms for minimal server-rendered auth pages."""

from django import forms


class SignupForm(forms.Form):
    email = forms.EmailField(label="KIIT email")
    display_name = forms.CharField(label="Display name", max_length=120)
    password = forms.CharField(label="Password", widget=forms.PasswordInput)


class EmailForm(forms.Form):
    email = forms.EmailField(label="KIIT email")


class LoginForm(forms.Form):
    email = forms.EmailField(label="KIIT email")
    password = forms.CharField(label="Password", widget=forms.PasswordInput)


class PasswordResetConfirmForm(forms.Form):
    token = forms.CharField(widget=forms.HiddenInput)
    new_password = forms.CharField(label="New password", widget=forms.PasswordInput)


class DeleteAccountForm(forms.Form):
    current_password = forms.CharField(label="Current password", widget=forms.PasswordInput)
