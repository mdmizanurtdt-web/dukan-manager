import sqlite3
import streamlit as st

db = sqlite3.connect("shop.db")
db.execute("""CREATE TABLE IF NOT EXISTS products(
    name TEXT PRIMARY KEY, price REAL, stock INTEGER)""")
db.execute("""CREATE TABLE IF NOT EXISTS sales(
    date TEXT DEFAULT (date('now','localtime')),
    name TEXT, qty INTEGER, total REAL)""")
db.execute("""CREATE TABLE IF NOT EXISTS baki(
    date TEXT DEFAULT (date('now','localtime')),
    customer TEXT, amount REAL)""")
db.execute("""CREATE TABLE IF NOT EXISTS costs(
    name TEXT PRIMARY KEY, cost REAL)""")
if "item" not in [r[1] for r in db.execute("PRAGMA table_info(baki)")]:
    db.execute("ALTER TABLE baki ADD COLUMN item TEXT")
    db.execute("ALTER TABLE baki ADD COLUMN qty INTEGER")


def done(message):
    """Save, then reload the page"""
    db.commit()
    st.session_state["msg"] = message
    st.rerun()


def show(rows):
    """Table with a narrow serial column"""
    if not rows:
        st.info("Nothing here yet")
        return
    data = [{"No.": str(i), **row} for i, row in enumerate(rows, 1)]
    st.dataframe(data, hide_index=True,
                 column_config={"No.": st.column_config.TextColumn(width=45)})


def sell(item, qty):
    """Reduce stock, record the sale, return the total"""
    price, have = db.execute(
        "SELECT price, stock FROM products WHERE name=?", (item,)).fetchone()
    if qty > have:
        st.error(f"Only {have} left in stock")
        return None
    db.execute("UPDATE products SET stock=stock-? WHERE name=?", (qty, item))
    db.execute("INSERT INTO sales(name,qty,total) VALUES(?,?,?)",
               (item, qty, price * qty))
    return price * qty


def bd_date(d):
    return "/".join(reversed(d.split("-")))


st.title("Shop Manager")
page = st.radio("Menu", ["Sales", "Products & Stock", "Credit Book", "Reports"],
                horizontal=True, label_visibility="collapsed")
st.divider()
if "msg" in st.session_state:
    st.success(st.session_state.pop("msg"))

names = [r[0] for r in db.execute("SELECT name FROM products ORDER BY rowid")]

# ---------- Home: Sales ----------
if page == "Sales":
    with st.form("sell", clear_on_submit=True):
        item = st.selectbox("Product", names)
        qty = st.number_input("Quantity", min_value=1, step=1)
        if st.form_submit_button("Sell") and item:
            total = sell(item, qty)
            if total is not None:
                done(f"Sold: {total:.0f} Tk")

    st.subheader("Today's Sales")
    today = db.execute("""SELECT name, qty, total FROM sales
        WHERE date=date('now','localtime') ORDER BY rowid""").fetchall()
    st.metric("Total", f"{sum(t for n, q, t in today):.0f} Tk")
    show([{"Product": n, "Quantity": str(q), "Amount": f"{t:.0f}"}
          for n, q, t in today])

# ---------- Products & Stock ----------
elif page == "Products & Stock":
    with st.form("add", clear_on_submit=True):
        name = st.text_input("Product name").strip()
        price = st.number_input("Selling price (Tk)", min_value=0.0)
        stock = st.number_input("Quantity", min_value=0, step=1)
        if st.form_submit_button("Add") and name:
            db.execute("""INSERT INTO products VALUES(?,?,?)
                ON CONFLICT(name) DO UPDATE SET
                stock = stock + excluded.stock,
                price = CASE WHEN excluded.price > 0
                        THEN excluded.price ELSE price END""",
                       (name, price, stock))
            done("Added")

    st.subheader("Stock")
    show([{"Product": n, "Price": f"{p:.0f}", "Stock": str(s)}
          for n, p, s in db.execute(
              "SELECT name, price, stock FROM products ORDER BY rowid")])

    with st.expander("Edit / Delete"):
        old = st.selectbox("Which product", names)
        if old:
            p, s = db.execute(
                "SELECT price, stock FROM products WHERE name=?",
                (old,)).fetchone()
            new = st.text_input("Correct name", old, key=f"n{old}").strip()
            new_p = st.number_input("Correct price", min_value=0.0,
                                    value=float(p), key=f"p{old}{p}")
            new_s = st.number_input("Correct stock", min_value=0,
                                    value=int(s), key=f"s{old}{s}")
            if st.button("Update") and new:
                if new != old and new in names:
                    st.error("A product with this name already exists")
                else:
                    db.execute("""UPDATE products SET name=?, price=?, stock=?
                        WHERE name=?""", (new, new_p, new_s, old))
                    db.execute("UPDATE sales SET name=? WHERE name=?",
                               (new, old))
                    db.execute("UPDATE OR REPLACE costs SET name=? WHERE name=?",
                               (new, old))
                    done("Updated")
            if st.checkbox("I want to delete this product", key=f"d{old}"):
                if st.button("Delete"):
                    db.execute("DELETE FROM products WHERE name=?", (old,))
                    done("Deleted")

# ---------- Credit Book ----------
elif page == "Credit Book":
    dues = db.execute("""SELECT customer, SUM(amount) FROM baki
        GROUP BY customer ORDER BY MIN(rowid)""").fetchall()
    give, pay = st.tabs(["Give Credit", "Receive Payment"])

    with give:
        with st.form("give", clear_on_submit=True):
            cust = st.text_input("Customer name").strip()
            item = st.selectbox("Item taken", names)
            qty = st.number_input("Quantity", min_value=1, step=1)
            if st.form_submit_button("Give Credit") and cust and item:
                total = sell(item, qty)
                if total is not None:
                    db.execute("""INSERT INTO baki(customer,amount,item,qty)
                        VALUES(?,?,?,?)""", (cust, total, item, qty))
                    done("Credit saved")

    with pay:
        with st.form("pay", clear_on_submit=True):
            payer = st.selectbox("Customer", [c for c, a in dues])
            paid = st.number_input("Amount paid (Tk)", min_value=0.0)
            if st.form_submit_button("Save Payment") and payer and paid > 0:
                db.execute("INSERT INTO baki(customer,amount) VALUES(?,?)",
                           (payer, -paid))
                done("Payment saved")

    st.subheader("Outstanding Dues")
    show([{"Customer": c, "Due": f"{a:.0f}"} for c, a in dues])

    who = st.selectbox("View customer history", [c for c, a in dues])
    if who:
        total = 0
        lines = []
        for d, it, q, amt in db.execute("""SELECT date, item, qty, amount
                FROM baki WHERE customer=? ORDER BY rowid""", (who,)):
            total += amt
            lines.append({
                "Date": bd_date(d),
                "Product": it or ("Payment" if amt < 0 else "-"),
                "Quantity": str(q or "-"),
                "Amount": f"{amt:.0f}",
                "Total due": f"{total:.0f}"})
        show(lines)
        with st.expander("Delete this customer"):
            st.warning(f"All credit history of {who} will be removed.")
            if st.checkbox("Yes, delete", key=f"dc{who}"):
                if st.button("Delete customer"):
                    db.execute("DELETE FROM baki WHERE customer=?", (who,))
                    done("Customer deleted")

# ---------- Reports ----------
else:
    today, month, all_time = db.execute("""SELECT
        COALESCE(SUM(CASE WHEN date=date('now','localtime')
            THEN total END), 0),
        COALESCE(SUM(CASE WHEN substr(date,1,7)=
            strftime('%Y-%m','now','localtime') THEN total END), 0),
        COALESCE(SUM(total), 0)
        FROM sales""").fetchone()
    profit = db.execute("""SELECT COALESCE(SUM(s.total - s.qty * c.cost), 0)
        FROM sales s JOIN costs c ON s.name = c.name""").fetchone()[0]

    a, b = st.columns(2)
    a.metric("Today's Sales", f"{today:.0f} Tk")
    b.metric("This Month", f"{month:.0f} Tk")
    a.metric("Total Sales", f"{all_time:.0f} Tk")
    b.metric("Total Profit", f"{profit:.0f} Tk")

    daily = db.execute("""SELECT date, SUM(total) FROM sales
        GROUP BY date ORDER BY date""").fetchall()
    if daily:
        st.bar_chart({"Date": [bd_date(d) for d, t in daily],
                      "Sales": [t for d, t in daily]},
                     x="Date", y="Sales", sort=False)

    with st.expander("Set purchase cost"):
        with st.form("cost"):
            pname = st.selectbox("Which product", names)
            cost = st.number_input("Cost per unit", min_value=0.0)
            if st.form_submit_button("Save") and pname:
                db.execute("INSERT OR REPLACE INTO costs VALUES(?,?)",
                           (pname, cost))
                done("Cost saved")
