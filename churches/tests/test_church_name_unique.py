import pytest
from churches.models import Church
from churches.serializers import ChurchCreateSerializer


@pytest.mark.django_db
def test_church_name_unique_case_insensitive_serializer():
    Church.objects.create(name="Central", country="UG")
    ser = ChurchCreateSerializer(data={"name": "central", "country": "UG"})
    assert not ser.is_valid()
    assert "name" in ser.errors
    assert any("already" in msg.lower() for msg in ser.errors["name"])  # error mentions already exists
