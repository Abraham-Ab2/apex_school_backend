from rest_framework.pagination import PageNumberPagination

class BaseStandardPagination(PageNumberPagination):
	"""Reusable base pagination class.

	Defaults chosen for consistency across the API; individual views/apps can
	inherit and adjust page_size / max_page_size if needed.
	"""
	page_size = 50  # sensible default; override per subclass if desired
	page_size_query_param = 'page_size'
	max_page_size = 200
	# Optional: allow clients to use ?page=<number>; DRF already supports this.
	# You can extend with ordering or extra metadata hooks later.

	def get_page_size(self, request):  # pragma: no cover - thin wrapper
		return super().get_page_size(request)
