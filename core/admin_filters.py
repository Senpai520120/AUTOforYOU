from django.contrib import admin

# A longer number does not fit the id column and the database refuses the query.
_MAX_ID_DIGITS = 18


class PersonFilter(admin.SimpleListFilter):
    """Opened by a link from the user card: hidden until the address names a person.

    A subclass gives ``person_q(pk)``: the rows that concern this account through any of several relations.
    """

    def lookups(self, request, model_admin):
        value = self.value()
        return [(value, f'користувач №{value}')] if value else []

    def queryset(self, request, queryset):
        value = self.value()
        if value is None:
            return queryset
        if not value.isdecimal() or len(value) > _MAX_ID_DIGITS:
            return queryset.none()
        return queryset.filter(self.person_q(value))
