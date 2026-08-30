from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("books/", views.book_list, name="book_list"),
    path("books/<int:pk>/", views.book_detail, name="book_detail"),
    path("register/", views.register, name="register"),
    path("login/", auth_views.LoginView.as_view(template_name="store/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(next_page="home"), name="logout"),
    path("cart/", views.cart_view, name="cart"),
    path("cart/add/<int:pk>/", views.add_to_cart, name="add_to_cart"),
    path("cart/update/<int:item_id>/", views.update_cart_item, name="update_cart_item"),
    path("cart/remove/<int:item_id>/", views.remove_from_cart, name="remove_from_cart"),
    path("checkout/", views.checkout, name="checkout"),
    path("payment/esewa/<int:order_id>/", views.esewa_payment, name="esewa_payment"),
    path("payment/esewa/success/", views.esewa_success, name="esewa_success"),
    path("payment/esewa/failure/", views.esewa_failure, name="esewa_failure"),
    path("orders/", views.order_history, name="order_history"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:order_id>/reorder/", views.reorder, name="reorder"),
    path("orders/item/<int:order_item_id>/add-to-cart/", views.add_order_item_to_cart, name="add_order_item_to_cart"),
    path("dashboard/", views.admin_dashboard, name="admin_dashboard"),
]
