# BookHub - Simple Django Online Book Store

A simple Django implementation of the BookHub online book store e-commerce
project (customer browsing/cart/checkout + Django admin for book/category/order
management), matching the modules described in the project report.

## Features
- Customer registration & login (Django auth)
- Book catalog with search (title/author) and category filter
- Book detail pages
- Shopping cart (add / update quantity / remove)
- Checkout that creates an Order + OrderItems and reduces stock
- Order history and order detail pages for customers
- Admin dashboard (`/dashboard/`) with counts + links into Django admin
- Full book/category/order/user management via Django's built-in admin site

## Setup

```bash
python -m venv venv
source venv/bin/activate      # venv\Scripts\activate on Windows
pip install -r requirements.txt

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Visit http://127.0.0.1:8000/ for the storefront and
http://127.0.0.1:8000/admin/ to manage books, categories, and orders.

## Project structure

```
bookhub/             Django project settings/urls
store/                Main app: models, views, forms, admin, templates
  models.py           Category, Book, Cart, CartItem, Order, OrderItem
  views.py            Storefront views (home, catalog, cart, checkout, orders)
  forms.py            Registration & checkout forms
  admin.py             Admin registrations (Book, Category, Order, etc.)
  templates/store/    HTML templates
  static/store/       style.css
```

## Notes
- Uses SQLite by default (no external database setup needed).
- Payment gateway, reviews, and recommendations are intentionally out of
  scope, matching the project report's stated limitations.
- After `createsuperuser`, log in at `/admin/` to add categories and books —
  the storefront will show them immediately.
