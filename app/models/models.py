from sqlalchemy import Column, Integer, String, Float, DateTime, Text, ForeignKey, Date, Numeric
from app.core.database import Base
from sqlalchemy.sql import func

class Role(Base):
    __tablename__ = "roles"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False)

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id"))


class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    upload_date = Column(DateTime, default=func.now())
    status = Column(String(50))

class Vendor(Base):
    __tablename__ = "vendors"
    id = Column(Integer, primary_key=True, index=True)
    vname = Column(String(255), nullable=False)
    vaddress = Column(Text)
    vcity = Column(String(100))
    vstate = Column(String(100))
    vPAN = Column(String(50))
    vGST = Column(String(50))

class Requisition(Base):
    __tablename__ = "requisitions"
    id = Column(Integer, primary_key=True, index=True)
    material = Column(String(255), nullable=False)
    materialtype = Column(String(100))
    qty = Column(Integer, nullable=False)
    make = Column(String(100))

class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id = Column(Integer, primary_key=True, index=True)
    po_number = Column(String(100), nullable=False)
    vendor_name = Column(String(255))
    qty = Column(Integer, nullable=False)
    delivery_date = Column(Date)

class PurchaseInvoice(Base):
    __tablename__ = "purchase_invoices"
    id = Column(Integer, primary_key=True, index=True)
    master = Column(String(100))
    vname = Column(String(255))
    invoice_date = Column(Date)
    total_amount = Column(Numeric(15, 2))
    address = Column(Text)

class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    vname_id = Column(Integer, ForeignKey("vendors.id"))
    materials = Column(String(255))
    qty = Column(Integer)
    rate = Column(Numeric(15, 2))
    amount = Column(Numeric(15, 2))
    gst = Column(Numeric(15, 2))

class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(100))
    description = Column(Text)
    severity = Column(String(50))
    status = Column(String(50))
    created_at = Column(DateTime, default=func.now())

class AnalyticsSummary(Base):
    __tablename__ = "analytics_summary"
    id = Column(Integer, primary_key=True, index=True)
    metric_name = Column(String(100))
    metric_value = Column(Numeric(15, 2))
    updated_at = Column(DateTime, default=func.now())

class VendorInsight(Base):
    __tablename__ = "vendor_insights"
    id = Column(Integer, primary_key=True, index=True)
    vname = Column(String(255), unique=True, index=True, nullable=False)
    category = Column(String(100))
    supply_history = Column(Text)
    volume = Column(Integer, default=0)
    periods = Column(Text)
    trend = Column(String(50))
    performance = Column(String(50))
    insights = Column(Text)
    details_json = Column(Text)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

class ExceptionCase(Base):
    __tablename__ = "exception_cases"
    id = Column(Integer, primary_key=True, index=True)
    vendor_name = Column(String(255), index=True)
    invoice_diff = Column(Text)
    history_diff = Column(Text)
    label = Column(String(100))
    ai_solution = Column(Text)
    is_emailed = Column(Integer, default=1)
    created_at = Column(DateTime, default=func.now())

class EmailLog(Base):
    __tablename__ = "email_logs"
    id = Column(Integer, primary_key=True, index=True)
    recipient = Column(String(255))
    topic = Column(String(255))
    body = Column(Text)
    sent_at = Column(DateTime, default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("exception_cases.id"))
    channel = Column(String(50))
    subject = Column(String(255))
    body = Column(Text)
    status = Column(String(50))
    sent_at = Column(DateTime, default=func.now())


from sqlalchemy.dialects.mysql import LONGBLOB

class RulebookFile(Base):
    __tablename__ = "rulebook_files"
    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    file_type = Column(String(100), nullable=False)
    file_size = Column(Integer, nullable=False)
    file_content = Column(LONGBLOB, nullable=False)
    vector_ids = Column(Text, nullable=True) # comma-separated ChromaDB document IDs
    upload_date = Column(DateTime, default=func.now())


