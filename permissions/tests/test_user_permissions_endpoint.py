import pytest
from django.urls import reverse
from django.contrib.auth.models import User, Group
from permissions.models import TemplateCategory, TemplatePermission, UserTemplatePermission, GroupTemplatePermission


@pytest.mark.django_db
def test_user_permissions_aggregate_direct_and_group(client):
    user = User.objects.create_user(username='alice', password='pw')
    other = User.objects.create_user(username='bob', password='pw')
    group = Group.objects.create(name='staff')
    user.groups.add(group)

    cat = TemplateCategory.objects.create(Category='system', description='System ops')
    perm_direct = TemplatePermission.objects.create(url_name='direct:view', label='Direct view', category=cat)
    perm_group = TemplatePermission.objects.create(url_name='group:view', label='Group view', category=cat)
    UserTemplatePermission.objects.create(user=user, template_permission=perm_direct)
    GroupTemplatePermission.objects.create(group=group, template_permission=perm_group)
    # A permission assigned to another user should not appear
    perm_other = TemplatePermission.objects.create(url_name='other:view', label='Other view', category=cat)
    UserTemplatePermission.objects.create(user=other, template_permission=perm_other)

    client.login(username='alice', password='pw')
    url = reverse('permissions:user-template-permissions-aggregate', args=[user.id])
    resp = client.get(url)
    assert resp.status_code == 200
    data = resp.json()
    assert data['user_id'] == user.id
    by_cat = data['permissions_by_category']
    assert 'System' in by_cat  # capitalized via model save
    flat = by_cat['System']
    names = {p['url_name']: p['source'] for p in flat}
    assert 'direct:view' in names
    assert 'group:view' in names
    assert 'other:view' not in names
    # Source flags
    assert names['direct:view'] in ('user', 'user_group')
    assert names['group:view'] in ('group', 'user_group')


@pytest.mark.django_db
def test_template_categories_all_endpoint(client):
    user = User.objects.create_user(username='alice', password='pw')
    TemplateCategory.objects.create(Category='alpha', description='Alpha desc')
    TemplateCategory.objects.create(Category='beta', description='Beta desc')
    client.login(username='alice', password='pw')
    url = reverse('permissions:template-categories-all')
    resp = client.get(url)
    assert resp.status_code == 200
    data = resp.json()
    assert data['count'] == 2
    categories = {c['category'] for c in data['results']}
    assert categories == {'alpha', 'beta'}


@pytest.mark.django_db
def test_template_permissions_all_endpoint(client):
    user = User.objects.create_user(username='alice', password='pw')
    cat = TemplateCategory.objects.create(Category='alpha', description='Alpha desc')
    TemplatePermission.objects.create(url_name='alpha:view', label='Alpha view', category=cat)
    TemplatePermission.objects.create(url_name='alpha:edit', label='Alpha edit', category=cat)
    client.login(username='alice', password='pw')
    url = reverse('permissions:template-permissions-all')
    resp = client.get(url)
    assert resp.status_code == 200
    data = resp.json()
    assert data['count'] == 2
    perms = {p['url_name'] for p in data['results']}
    assert perms == {'alpha:view', 'alpha:edit'}
