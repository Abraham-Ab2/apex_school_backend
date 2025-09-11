from common.pagination import BaseStandardPagination


class SchoolPageNumberPagination(BaseStandardPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200
