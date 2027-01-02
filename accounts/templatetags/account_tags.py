from django import template

from accounts import students

register = template.Library()

register.filter("display_name", students.display_name)
register.filter("is_verified_student", students.is_verified_student)
