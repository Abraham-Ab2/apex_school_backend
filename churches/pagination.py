from common.pagination import BaseStandardPagination


class ChurchPageNumberPagination(BaseStandardPagination):
	"""Pagination class for Church list endpoints.

	Defaults:
	- page_size: 50 (matches existing global expectation)
	- page_size_query_param: 'page_size' (allows client override)
	- max_page_size: 200 (guards against excessively large requests)
	"""
	page_size = 50
	page_size_query_param = 'page_size'
	max_page_size = 200
