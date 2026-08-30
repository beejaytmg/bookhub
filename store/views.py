import base64
import hashlib
import hmac
import json
import os
import uuid
from decimal import Decimal
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import CheckoutForm, RegisterForm
from .models import Book, Cart, CartItem, Category, Order, OrderItem


# eSewa ePay V2 UAT configuration.
# For local testing these defaults are sufficient. For production, put secrets
# in environment variables instead of committing them to source control.
if not hasattr(settings, "ESEWA_PRODUCT_CODE"):
    settings.ESEWA_PRODUCT_CODE = os.getenv("ESEWA_PRODUCT_CODE", "EPAYTEST")
if not hasattr(settings, "ESEWA_SECRET_KEY"):
    settings.ESEWA_SECRET_KEY = os.getenv("ESEWA_SECRET_KEY", "8gBm/:&EnhH.1/q")
if not hasattr(settings, "ESEWA_PAYMENT_URL"):
    settings.ESEWA_PAYMENT_URL = os.getenv(
        "ESEWA_PAYMENT_URL",
        "https://rc-epay.esewa.com.np/api/epay/main/v2/form",
    )


def home(request):
    categories = Category.objects.all()
    featured_books = Book.objects.order_by("-created_at")[:8]
    return render(request, "store/home.html", {
        "categories": categories,
        "featured_books": featured_books,
    })


def book_list(request):
    books = Book.objects.all()
    query = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "")

    if query:
        books = books.filter(Q(title__icontains=query) | Q(author__icontains=query))
    if category_id:
        books = books.filter(category_id=category_id)

    categories = Category.objects.all()
    return render(request, "store/book_list.html", {
        "books": books,
        "categories": categories,
        "query": query,
        "selected_category": category_id,
    })


def book_detail(request, pk):
    book = get_object_or_404(Book, pk=pk)
    return render(request, "store/book_detail.html", {"book": book})


def register(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            Cart.objects.create(user=user)
            login(request, user)
            messages.success(request, "Account created. Welcome to BookHub!")
            return redirect("home")
    else:
        form = RegisterForm()
    return render(request, "store/register.html", {"form": form})


def _get_or_create_cart(user):
    cart, _ = Cart.objects.get_or_create(user=user)
    return cart


@login_required
def cart_view(request):
    cart = _get_or_create_cart(request.user)
    return render(request, "store/cart.html", {"cart": cart})


@login_required
def add_to_cart(request, pk):
    book = get_object_or_404(Book, pk=pk)
    cart = _get_or_create_cart(request.user)
    item, created = CartItem.objects.get_or_create(cart=cart, book=book)
    if not created:
        item.quantity += 1
    item.save()
    messages.success(request, f'"{book.title}" added to cart.')
    return redirect(request.META.get("HTTP_REFERER", "book_list"))


@login_required
def update_cart_item(request, item_id):
    item = get_object_or_404(CartItem, pk=item_id, cart__user=request.user)
    if request.method == "POST":
        quantity = int(request.POST.get("quantity", 1))
        if quantity <= 0:
            item.delete()
        else:
            item.quantity = quantity
            item.save()
    return redirect("cart")


@login_required
def remove_from_cart(request, item_id):
    item = get_object_or_404(CartItem, pk=item_id, cart__user=request.user)
    item.delete()
    messages.success(request, "Item removed from cart.")
    return redirect("cart")


@login_required
def checkout(request):
    cart = _get_or_create_cart(request.user)
    if not cart.items.exists():
        messages.error(request, "Your cart is empty.")
        return redirect("cart")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            for item in cart.items.select_related("book"):
                if item.quantity > item.book.stock:
                    messages.error(request, f'Not enough stock for "{item.book.title}".')
                    return redirect("cart")

            # Create the order first, but do NOT reduce stock or empty the cart
            # until eSewa confirms the payment.
            order = Order.objects.create(
                user=request.user,
                address=form.cleaned_data["address"],
                total_amount=cart.total(),
                payment_status="pending",
                transaction_uuid=f"BOOKHUB-{uuid.uuid4().hex[:20]}",
            )

            for item in cart.items.select_related("book"):
                OrderItem.objects.create(
                    order=order,
                    book=item.book,
                    book_title=item.book.title,
                    price=item.book.price,
                    quantity=item.quantity,
                )

            return redirect("esewa_payment", order_id=order.id)
    else:
        form = CheckoutForm()

    return render(request, "store/checkout.html", {"cart": cart, "form": form})


def _esewa_signature(message, secret_key):
    return base64.b64encode(
        hmac.new(
            secret_key.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).digest()
    ).decode("utf-8")


def _verify_esewa_response(data):
    signed_field_names = data.get("signed_field_names", "")
    signature = data.get("signature", "")

    if not signed_field_names or not signature:
        return False

    message = ",".join(
        f"{field}={data.get(field, '')}" for field in signed_field_names.split(",")
    )
    expected = _esewa_signature(message, settings.ESEWA_SECRET_KEY)
    return hmac.compare_digest(signature, expected)


@login_required
def esewa_payment(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)

    if order.payment_status == "paid":
        return redirect("order_detail", pk=order.id)

    amount = order.total_amount
    tax_amount = Decimal("0")
    service_charge = Decimal("0")
    delivery_charge = Decimal("0")
    total_amount = amount + tax_amount + service_charge + delivery_charge

    # eSewa requires the signed values in this exact order.
    signed_field_names = "total_amount,transaction_uuid,product_code"
    message = (
        f"total_amount={total_amount},"
        f"transaction_uuid={order.transaction_uuid},"
        f"product_code={settings.ESEWA_PRODUCT_CODE}"
    )
    signature = _esewa_signature(message, settings.ESEWA_SECRET_KEY)

    context = {
        "esewa_url": settings.ESEWA_PAYMENT_URL,
        "amount": amount,
        "tax_amount": tax_amount,
        "total_amount": total_amount,
        "transaction_uuid": order.transaction_uuid,
        "product_code": settings.ESEWA_PRODUCT_CODE,
        "product_service_charge": service_charge,
        "product_delivery_charge": delivery_charge,
        "success_url": request.build_absolute_uri("/payment/esewa/success/"),
        "failure_url": request.build_absolute_uri("/payment/esewa/failure/"),
        "signed_field_names": signed_field_names,
        "signature": signature,
        "order": order,
    }
    return render(request, "store/esewa_payment.html", context)


@login_required
def esewa_success(request):
    encoded_data = request.GET.get("data")
    if not encoded_data:
        messages.error(request, "eSewa did not return payment data.")
        return redirect("order_history")

    try:
        decoded = base64.b64decode(encoded_data).decode("utf-8")
        data = json.loads(decoded)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        messages.error(request, "Invalid eSewa payment response.")
        return redirect("order_history")

    if not _verify_esewa_response(data):
        messages.error(request, "eSewa payment verification failed.")
        return redirect("order_history")

    order = get_object_or_404(
        Order,
        transaction_uuid=data.get("transaction_uuid"),
        user=request.user,
    )

    paid_amount = Decimal(str(data.get("total_amount", "0")))
    if (
        data.get("status") != "COMPLETE"
        or data.get("product_code") != settings.ESEWA_PRODUCT_CODE
        or paid_amount != order.total_amount
    ):
        order.payment_status = "failed"
        order.save(update_fields=["payment_status"])
        messages.error(request, "Payment was not completed or amount did not match.")
        return redirect("order_detail", pk=order.id)

    # Prevent duplicate stock deduction if eSewa redirects more than once.
    if order.payment_status != "paid":
        for item in order.items.select_related("book"):
            if item.book and item.quantity > item.book.stock:
                messages.error(request, f'Not enough stock for "{item.book_title}".')
                return redirect("order_detail", pk=order.id)

        for item in order.items.select_related("book"):
            if item.book:
                item.book.stock -= item.quantity
                item.book.save(update_fields=["stock"])

        cart = _get_or_create_cart(request.user)
        cart.items.all().delete()

    order.payment_status = "paid"
    order.transaction_code = data.get("transaction_code", "")
    order.save(update_fields=["payment_status", "transaction_code"])

    messages.success(request, "eSewa payment successful! Your order has been placed.")
    return redirect("order_detail", pk=order.id)


@login_required
def esewa_failure(request):
    transaction_uuid = request.GET.get("transaction_uuid")
    if transaction_uuid:
        order = Order.objects.filter(
            transaction_uuid=transaction_uuid, user=request.user
        ).first()
        if order and order.payment_status != "paid":
            order.payment_status = "failed"
            order.save(update_fields=["payment_status"])
    messages.error(request, "eSewa payment was cancelled or failed.")
    return redirect("order_history")


@login_required
def order_history(request):
    orders = Order.objects.filter(user=request.user)
    return render(request, "store/order_history.html", {"orders": orders})


@login_required
def order_detail(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user)
    return render(request, "store/order_detail.html", {"order": order})


@login_required
def reorder(request, order_id):
    """Add items from a previous order back to the cart."""
    order = get_object_or_404(Order, id=order_id, user=request.user)
    cart = _get_or_create_cart(request.user)
    
    # Add all items from the order to the cart
    for item in order.items.all():
        if item.book and item.book.in_stock():
            cart_item, created = CartItem.objects.get_or_create(cart=cart, book=item.book)
            if not created:
                cart_item.quantity += item.quantity
            else:
                cart_item.quantity = item.quantity
            cart_item.save()
        else:
            if item.book:
                messages.warning(request, f'"{item.book_title}" is out of stock and was not added.')
            else:
                messages.warning(request, f'"{item.book_title}" is no longer available.')
    
    messages.success(request, "Items from this order have been added to your cart.")
    return redirect("checkout")


@login_required
def add_order_item_to_cart(request, order_item_id):
    """Add a single item from an order to the cart."""
    order_item = get_object_or_404(OrderItem, id=order_item_id, order__user=request.user)
    
    if not order_item.book:
        messages.error(request, f'"{order_item.book_title}" is no longer available.')
        return redirect("order_detail", pk=order_item.order.id)
    
    if not order_item.book.in_stock():
        messages.error(request, f'"{order_item.book.title}" is out of stock.')
        return redirect("order_detail", pk=order_item.order.id)
    
    cart = _get_or_create_cart(request.user)
    cart_item, created = CartItem.objects.get_or_create(cart=cart, book=order_item.book)
    
    if not created:
        cart_item.quantity += order_item.quantity
    else:
        cart_item.quantity = order_item.quantity
    cart_item.save()
    
    messages.success(request, f'"{order_item.book.title}" has been added to your cart.')
    return redirect("cart")


def _is_staff(user):
    return user.is_staff


@login_required
@user_passes_test(_is_staff)
def admin_dashboard(request):
    context = {
        "book_count": Book.objects.count(),
        "order_count": Order.objects.count(),
        "user_count": Cart.objects.count(),
        "recent_orders": Order.objects.all()[:5],
    }
    return render(request, "store/admin_dashboard.html", context)
