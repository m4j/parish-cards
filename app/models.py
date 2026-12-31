from sqlalchemy.ext.hybrid import Comparator, hybrid_property
from sqlalchemy import func
from . import db

import uuid
import logging
from collections import namedtuple
from markupsafe import Markup

logger = logging.getLogger(__name__)

class IdentityMixin:
    guid = db.Column(db.Uuid(native_uuid=False), unique=True, nullable=False, default=uuid.uuid4)

class CaseInsensitiveComparator(Comparator):
    def __eq__(self, other):
        return func.lower(self.__clause_element__()) == func.lower(other)

class Service(db.Model):
    __tablename__ = 'service'
    name          = db.Column(db.String)
    ru_name       = db.Column(db.String, unique=True)
    prosphoras    = db.relationship('Prosphora', back_populates='service')

    __table_args__ = (
        db.PrimaryKeyConstraint('name'),
        db.UniqueConstraint('ru_name'),
    )

    def __init__(self, name, ru_name):
        self.name = name
        self.ru_name = ru_name

class Prosphora(IdentityMixin, db.Model):
    __tablename__ = 'prosphora'
    last_name           = db.Column(db.String, default='')
    first_name          = db.Column(db.String, default='')
    family_name         = db.Column(db.String)
    ru_last_name        = db.Column(db.String)
    ru_first_name       = db.Column(db.String)
    ru_family_name      = db.Column(db.String)
    p_last_name         = db.Column(db.String)
    p_first_name        = db.Column(db.String)
    quantity            = db.Column(db.Integer, default=1)
    paid_through        = db.Column(db.String)
    liturgy             = db.Column(db.String, db.ForeignKey('service.name'), nullable=False)
    service             = db.relationship('Service', uselist=False, back_populates='prosphoras')
    notes               = db.Column(db.String)
    person              = db.relationship('Person', back_populates='prosphora')

    payments            = db.relationship(
        'PaymentSubProsphora',
        back_populates='membership',
        primaryjoin="and_(PaymentSubProsphora.last_name==Prosphora.last_name, "
                        "or_(and_(PaymentSubProsphora.first_name.is_(None), Prosphora.first_name.is_(None)), "
                            "PaymentSubProsphora.first_name==Prosphora.first_name))",
        order_by=lambda: [PaymentSubProsphora.paid_from, PaymentSubProsphora.paid_through]
    )

    __table_args__ = (
        db.PrimaryKeyConstraint('last_name', 'first_name'),
        db.ForeignKeyConstraint(
            ['p_last_name', 'p_first_name'], ['person.last', 'person.first']
        ),
        db.ForeignKeyConstraint(
            ['liturgy'], ['service.name']
        )
    )

    def full_name(self):
        """Return the full name of the member."""
        name = self.last_name
        if self.first_name:
            name = f"{self.last_name}, {self.first_name}"
        return name

    def __repr__(self):
        return self.full_name()
    
    @hybrid_property
    def i_last_name(self):
        return self.last_name.lower()

    @i_last_name.inplace.comparator
    @classmethod
    def _i_last_name_comparator(cls) -> CaseInsensitiveComparator:
        return CaseInsensitiveComparator(cls.last_name)

    @hybrid_property
    def i_first_name(self):
        return self.first_name.lower()

    @i_first_name.inplace.comparator
    @classmethod
    def _i_first_name_comparator(cls) -> CaseInsensitiveComparator:
        return CaseInsensitiveComparator(cls.first_name)


class Card(IdentityMixin, db.Model):
    __tablename__ = 'card'
    last_name           = db.Column(db.String)
    first_name          = db.Column(db.String)
    membership_from       = db.Column(db.String)
    membership_through    = db.Column(db.String)
    membership_termination_reason = db.Column(db.String, db.ForeignKey('membership_termination.reason'))
    membership_termination = db.relationship('MembershipTermination', uselist=False, viewonly=True)
    dues_amount           = db.Column(db.Integer)
    dues_paid_through     = db.Column(db.String)
    notes                 = db.Column(db.String)
    application_guid      = db.Column(db.Uuid(native_uuid=False), db.ForeignKey('application.guid'))
    application           = db.relationship('Application', back_populates='card')
    person                = db.relationship('Person', back_populates='card')
    payments              = db.relationship('PaymentSubDues', back_populates='membership')

    @hybrid_property
    def i_last_name(self):
        return self.last_name.lower()

    @i_last_name.inplace.comparator
    @classmethod
    def _i_last_name_comparator(cls) -> CaseInsensitiveComparator:
        return CaseInsensitiveComparator(cls.last_name)

    @hybrid_property
    def i_first_name(self):
        return self.first_name.lower()

    @i_first_name.inplace.comparator
    @classmethod
    def _i_first_name_comparator(cls) -> CaseInsensitiveComparator:
        return CaseInsensitiveComparator(cls.first_name)

    def __init__(self, app, person, applicant, as_of_date):
        self.application = app
        self.person = person
        person.ru_last_name = applicant.ru_name_last
        person.ru_first_name = applicant.ru_name_first
        person.ru_patronymic_name = applicant.ru_name_patronymic
        self.membership_from = as_of_date
        self.dues_amount = applicant.dues_amount

    __table_args__ = (
        db.PrimaryKeyConstraint('last_name', 'first_name'),
        db.ForeignKeyConstraint(
            ['last_name', 'first_name'], ['person.last', 'person.first']
        )
    )
    def full_name(self):
        """Return the full name of the member."""
        name = self.last_name
        if self.first_name:
            name = f"{self.last_name}, {self.first_name}"
        return name

    def __repr__(self):
        return f'{self.full_name()}{" †" if self.membership_termination_reason == "Deceased" else ""}'

class MembershipTermination(IdentityMixin, db.Model):
    __tablename__ = 'membership_termination'

    reason = db.Column(db.String, nullable=False, primary_key=True)
    note = db.Column(db.String)

    def __repr__(self):
        return f'MembershipTermination({self.reason})'

def get_postal_code(zip_code):
    return zip_code.split('-')[0].strip()

def get_plus4(zip_code):
    split = zip_code.split('-')
    return split[1].strip() if len(split) > 1 else None

def _format_name(first, last, ru_first, ru_patronymic, ru_last, status):
    name = f'{last}, {first}'
    if ru_first and ru_last:
        ru_name = f'{ru_first} {ru_patronymic}' if ru_patronymic else ru_first
        name = f'{name} ({ru_last}, {ru_name})'
    return f'{name} †' if status == 'Deceased' else name

class Person(IdentityMixin, db.Model):
    __tablename__ = 'person'
    last    = db.Column(db.String)
    first   = db.Column(db.String)
    other_name          = db.Column(db.String)
    middle_name         = db.Column(db.String)
    maiden_name         = db.Column(db.String)
    ru_last_name        = db.Column(db.String)
    ru_maiden_name      = db.Column(db.String)
    ru_first_name       = db.Column(db.String)
    ru_other_name       = db.Column(db.String)
    ru_patronymic_name  = db.Column(db.String)
    email   = db.Column(db.String)
    home_phone     = db.Column(db.String)
    mobile_phone   = db.Column(db.String)
    work_phone     = db.Column(db.String)
    gender         = db.Column(db.String)
    address        = db.Column(db.String)
    city           = db.Column(db.String)
    state_region   = db.Column(db.String)
    postal_code    = db.Column(db.String)
    plus_4         = db.Column(db.String)
    date_of_birth  = db.Column(db.String)
    date_of_death  = db.Column(db.String)
    note           = db.Column(db.String)
    card           = db.relationship('Card', uselist=False, back_populates='person')
    prosphora      = db.relationship('Prosphora', uselist=False, back_populates='person')
    marriage       = db.relationship(
        'Marriage',
        uselist=False,
        primaryjoin = '\
            or_(and_(foreign(Person.last) == Marriage.husband_last, foreign(Person.first) == Marriage.husband_first),\
                and_(foreign(Person.last) == Marriage.wife_last, foreign(Person.first) == Marriage.wife_first))'
    )

    __table_args__ = (
        db.PrimaryKeyConstraint('last', 'first'),
    )

    def __init__(self, app=None, applicant=None):
        if app is None or applicant is None:
            return
        self.last = applicant.en_name_last
        self.first = applicant.en_name_first
        self.ru_last_name = applicant.ru_name_last
        self.ru_first_name = applicant.ru_name_first
        self.ru_patronymic_name = applicant.ru_name_patronymic
        self.email = app.email
        self.home_phone = app.home_phone
        self.mobile_phone = app.cell_phone
        self.gender = app.gender
        self.address = app.street
        self.city = app.city
        self.state_region = app.state
        self.postal_code = get_postal_code(app.zip_code)
        self.plus_4 = get_plus4(app.zip_code)

    @hybrid_property
    def i_last(self):
        return self.last.lower()

    @i_last.inplace.comparator
    @classmethod
    def _i_last_comparator(cls):
        return CaseInsensitiveComparator(cls.last)

    @hybrid_property
    def i_first(self):
        return self.first.lower()

    @i_first.inplace.comparator
    @classmethod
    def _i_first_comparator(cls):
        return CaseInsensitiveComparator(cls.first)

    def update_from(self, other):
        self.last         = other.last
        self.first        = other.first
        self.other_name   = other.other_name
        self.middle_name  = other.middle_name
        self.maiden_name  = other.maiden_name
        self.ru_last_name = other.ru_last_name
        self.ru_maiden_name = other.ru_maiden_name
        self.ru_first_name = other.ru_first_name
        self.ru_other_name = other.ru_other_name
        self.ru_patronymic_name = other.ru_patronymic_name
        self.email        = other.email
        self.home_phone   = other.home_phone
        self.mobile_phone = other.mobile_phone
        self.work_phone   = other.work_phone
        self.gender       = other.gender
        self.address      = other.address
        self.city         = other.city
        self.state_region = other.state_region
        self.postal_code  = other.postal_code
        self.plus_4       = other.plus_4
        self.date_of_birth = other.date_of_birth
        self.date_of_death = other.date_of_death
        self.note         = other.note

    @classmethod
    def make_spouse(cls, app, applicant):
        spouse = cls(app, applicant)
        spouse.email = app.spouse_email
        spouse.mobile_phone = app.spouse_cell_phone
        spouse.gender = 'F' if app.gender == 'M' else 'M'
        return spouse

    def full_name(self):
        return f'{self.last}, {self.first}'

    def full_name_address(self):
        return f'{self.full_name()} ({self.address}, {self.city} {self.state_region} {self.postal_code})'

    @property
    def spouse(self) -> 'Person':
        m = self.marriage
        if m is None:
            return None
        return m.wife if m.husband == self else m.husband

    @property
    def status(self) -> str:
        return 'Deceased' if self.date_of_death else 'Active'

    @classmethod
    def find_all_by_name(cls, name):
        selected = f'%{name}%'
        rows = db.session.scalars(
            db.select(Person).filter(
                db.or_(
                    Person.last.like(selected),
                    Person.first.like(selected),
                    Person.other_name.like(selected),
                    Person.middle_name.like(selected),
                    Person.maiden_name.like(selected),
                    Person.ru_last_name.like(selected),
                    Person.ru_maiden_name.like(selected),
                    Person.ru_first_name.like(selected),
                    Person.ru_other_name.like(selected),
                    Person.ru_patronymic_name.like(selected),
                    Person.email.like(selected),
                    Person.home_phone.like(selected),
                    Person.mobile_phone.like(selected),
                    Person.work_phone.like(selected),
                    Person.address.like(selected),
                    Person.city.like(selected),
                    Person.state_region.like(selected),
                    Person.postal_code.like(selected),
                    Person.plus_4.like(selected),
                    Person.note.like(selected)
                )
            )
            .order_by(Person.last, Person.first)
        ).all()
        return rows

    def format_name(self):
        return _format_name(
            first=self.first,
            last=self.last,
            ru_first=self.ru_first_name,
            ru_patronymic=self.ru_patronymic_name,
            ru_last=self.ru_last_name,
            status=self.status
        )


class Marriage(db.Model):
    __tablename__ = 'marriage'
    husband_last   = db.Column(db.String)
    husband_first  = db.Column(db.String)
    wife_last      = db.Column(db.String)
    wife_first     = db.Column(db.String)

    @hybrid_property
    def i_husband_first(self):
        return self.husband_first.lower()

    @i_husband_first.inplace.comparator
    @classmethod
    def _i_husband_first_comparator(cls):
        return CaseInsensitiveComparator(cls.husband_first)

    @hybrid_property
    def i_husband_last(self):
        return self.husband_last.lower()

    @i_husband_last.inplace.comparator
    @classmethod
    def _i_husband_last_comparator(cls):
        return CaseInsensitiveComparator(cls.husband_last)

    @hybrid_property
    def i_wife_first(self):
        return self.wife_first.lower()

    @i_wife_first.inplace.comparator
    @classmethod
    def _i_wife_first_comparator(cls):
        return CaseInsensitiveComparator(cls.wife_first)

    @hybrid_property
    def i_wife_last(self):
        return self.wife_last.lower()

    @i_wife_last.inplace.comparator
    @classmethod
    def _i_wife_last_comparator(cls):
        return CaseInsensitiveComparator(cls.wife_last)

    def __init__(self, husband, wife):
        self.husband = husband
        self.wife = wife

    __table_args__ = (
        db.PrimaryKeyConstraint(
            'husband_last',
            'husband_first',
            'wife_last',
            'wife_first'
        ),
        db.ForeignKeyConstraint(
            ['husband_last', 'husband_first'], ['person.last', 'person.first']
        ),
        db.ForeignKeyConstraint(
            ['wife_last', 'wife_first'], ['person.last', 'person.first']
        ),
    )

    husband = db.relationship(
        'Person',
        foreign_keys = [husband_last, husband_first]
    )
    wife = db.relationship(
        'Person',
        foreign_keys = [wife_last, wife_first]
    )

class Application(IdentityMixin, db.Model):
    __tablename__ = 'application'
    ru_name               = db.Column(db.String, nullable=False)
    en_name               = db.Column(db.String, nullable=False)
    saints_day            = db.Column(db.String)
    gender                = db.Column(db.String(1))

    spouse_ru_name        = db.Column(db.String)
    spouse_en_name        = db.Column(db.String)
    spouse_saints_day     = db.Column(db.String)
    spouse_religion_denomination = db.Column(db.String)

    street                = db.Column(db.String, nullable=False)
    city                  = db.Column(db.String, nullable=False)
    state                 = db.Column(db.String, nullable=False)
    zip_code              = db.Column(db.String, nullable=False)
    home_phone            = db.Column(db.String)
    cell_phone            = db.Column(db.String)
    email                 = db.Column(db.String)
    spouse_cell_phone     = db.Column(db.String)
    spouse_email          = db.Column(db.String)

    child1_name           = db.Column(db.String)
    child1_saints_day     = db.Column(db.String)
    child1_age            = db.Column(db.Integer)

    child2_name           = db.Column(db.String)
    child2_saints_day     = db.Column(db.String)
    child2_age            = db.Column(db.Integer)

    child3_name           = db.Column(db.String)
    child3_saints_day     = db.Column(db.String)
    child3_age            = db.Column(db.Integer)

    child4_name           = db.Column(db.String)
    child4_saints_day     = db.Column(db.String)
    child4_age            = db.Column(db.Integer)

    child5_name           = db.Column(db.String)
    child5_saints_day     = db.Column(db.String)
    child5_age            = db.Column(db.Integer)

    interests             = db.Column(db.String)

    signature_date        = db.Column(db.String, nullable=False)
    spouse_signature_date = db.Column(db.String)
    card                  = db.relationship('Card', back_populates='application')

    __table_args__ = (
        db.PrimaryKeyConstraint('guid'),
    )

    def _format_names(self, name, glue, spouse_name):
        if spouse_name:
            return f'{name} {glue} {spouse_name}'
        return name

    def format_en_names(self):
        return self._format_names(self.en_name, 'and', self.spouse_en_name)

    def format_ru_names(self):
        return self._format_names(self.ru_name, 'и', self.spouse_ru_name)

    def is_registered(self):
        return len(self.card) > 0

class PaymentMethod(db.Model):
    __tablename__ = 'payment_method'
    method        = db.Column(db.String, primary_key=True)
    section       = db.Column(db.Integer)
    section_name  = db.Column(db.String)
    display_short = db.Column(db.String)
    display_full  = db.Column(db.String)
    display_long  = db.Column(db.String)
    validation_message = db.Column(db.String)

class PaymentCommonMixin:
    payor         = db.Column(db.String, nullable=False)
    date          = db.Column(db.String, nullable=False)

    @db.declared_attr
    def method(cls):
        return db.Column(db.String, db.ForeignKey('payment_method.method'), nullable=False)
    
    identifier    = db.Column(db.String, default='')
    amount        = db.Column(db.Integer)
    comment       = db.Column(db.String)

    @db.declared_attr
    def payment_method(self):
        return db.relationship(PaymentMethod, uselist=False, viewonly=True)

class Payment(IdentityMixin, PaymentCommonMixin, db.Model):
    __tablename__ = 'payment'
    record_id     = db.Column(db.String,
                        db.ForeignKey('record_sheet.identifier',
                                    onupdate='CASCADE',
                                    ondelete='SET DEFAULT'),
                        default='9999-12-31')

    __table_args__ = (
        db.PrimaryKeyConstraint(
            'payor',
            'date',
            'method',
            'identifier'
        ),
    )

    dues      = db.relationship(
        'PaymentSubDues', 
        back_populates='payment', 
        cascade="all, delete-orphan",
        primaryjoin="and_(Payment.payor==PaymentSubDues.payor, "
                   "Payment.date==PaymentSubDues.date, "
                   "Payment.method==PaymentSubDues.method, "
                   "or_(and_(Payment.identifier==PaymentSubDues.identifier), "
                   "and_(Payment.identifier.is_(None), PaymentSubDues.identifier.is_(None))))"
    )
    prosphora = db.relationship(
        'PaymentSubProsphora', 
        back_populates='payment', 
        cascade="all, delete-orphan",
        primaryjoin="and_(Payment.payor==PaymentSubProsphora.payor, "
                   "Payment.date==PaymentSubProsphora.date, "
                   "Payment.method==PaymentSubProsphora.method, "
                   "or_(and_(Payment.identifier==PaymentSubProsphora.identifier), "
                   "and_(Payment.identifier.is_(None), PaymentSubProsphora.identifier.is_(None))))"
    )
    misc      = db.relationship(
        'PaymentSubMisc', 
        back_populates='payment', 
        cascade="all, delete-orphan",
        primaryjoin="and_(Payment.payor==PaymentSubMisc.payor, "
                   "Payment.date==PaymentSubMisc.date, "
                   "Payment.method==PaymentSubMisc.method, "
                   "or_(and_(Payment.identifier==PaymentSubMisc.identifier), "
                   "and_(Payment.identifier.is_(None), PaymentSubMisc.identifier.is_(None))))"
    )
    record_sheet = db.relationship('RecordSheet', back_populates='payments')

    def get_combined_description_markup(self):
        """Generate a combined description from all subpayments."""
        descriptions = []
        
        # Add descriptions from dues subpayments
        for sub in self.dues:
            descriptions.append(sub.description())
        
        # Add descriptions from prosphora subpayments
        for sub in self.prosphora:
            descriptions.append(sub.description())
        
        # Add descriptions from misc subpayments
        for sub in self.misc:
            descriptions.append(sub.description())
        
        # Join with HTML line breaks and mark as safe for HTML rendering
        return Markup('<br>'.join(descriptions)) if descriptions else ''

    def get_combined_amount_markup(self):
        """Generate a combined amount list from all subpayments."""
        amounts = []
        
        # Add amounts from dues subpayments
        for sub in self.dues:
            amounts.append(str(sub.amount))
        
        # Add amounts from prosphora subpayments
        for sub in self.prosphora:
            amounts.append(str(sub.amount))
        
        # Add amounts from misc subpayments
        for sub in self.misc:
            amounts.append(str(sub.amount))
        
        # Return empty string if there's only one subpayment, otherwise join with HTML line breaks
        if len(amounts) <= 1:
            return ''
        else:
            return Markup('<br>'.join(amounts))

class PaymentSubMixin(IdentityMixin, PaymentCommonMixin):
    @db.declared_attr.directive
    def __table_args__(cls):
        return (
            db.PrimaryKeyConstraint('guid'),
            db.ForeignKeyConstraint(
                ['payor', 'date', 'method', 'identifier'],
                ['payment.payor', 'payment.date', 'payment.method', 'payment.identifier'],
                onupdate='CASCADE'
            ),
        )

class NameAndRangeMixin:
    last_name     = db.Column(db.String)
    first_name    = db.Column(db.String)

    @db.declared_attr
    def paid_from(cls):
        return db.Column(db.String, db.ForeignKey('yyyy_mm.year_month'))
    
    @db.declared_attr
    def paid_through(cls):
        return db.Column(db.String, db.ForeignKey('yyyy_mm.year_month'))
    
    @db.declared_attr
    def paid_from_year_month(cls):
        return db.relationship(
            'YearMonth',
            foreign_keys=[cls.paid_from],
            primaryjoin=lambda: cls.paid_from == YearMonth.year_month,
            uselist=False,
            viewonly=True
        )

    @db.declared_attr
    def paid_through_year_month(cls):
        return db.relationship(
            'YearMonth',
            foreign_keys=[cls.paid_through],
            primaryjoin=lambda: cls.paid_through == YearMonth.year_month,
            uselist=False,
            viewonly=True
        )

    def format_date_range(self):
        """Format the date range using English month and year from YearMonth records."""
        # Use the get_components function instead of database lookups
        from_components = YearMonth.get_components(self.paid_from)
        through_components = YearMonth.get_components(self.paid_through)
        
        if not from_components or not through_components:
            return f"{self.paid_from} - {self.paid_through}"
            
        if from_components.en_mon_yy == through_components.en_mon_yy:
            return from_components.en_mon_yy
        if from_components.en_yy == through_components.en_yy:
            # Same year, use just month for start date
            return f"{from_components.en_mon}–{through_components.en_mon_yy}"
        else:
            # Different years, show full month-year for both
            return f"{from_components.en_mon_yy}–{through_components.en_mon_yy}"
    
    def full_name(self):
        """Return the full name of the member."""
        name = self.last_name
        if self.first_name:
            name = f"{self.last_name}, {self.first_name}"
        return name
    
    def description(self):
        """Return a formatted description of the payment range."""
        result = f"{self.full_name()} {self.format_date_range()}"
        return result

class PaymentSubDues(PaymentSubMixin, NameAndRangeMixin, db.Model):
    __tablename__ = 'payment_sub_dues'

    @db.declared_attr.directive
    def __table_args__(cls):
        return PaymentSubMixin.__table_args__ + (
            db.ForeignKeyConstraint(
                ['last_name', 'first_name'],
                ['card.last_name', 'card.first_name']
            ),
        )

    payment = db.relationship(Payment, back_populates='dues')
    membership = db.relationship(
        Card,
        back_populates='payments',
        order_by=lambda: [PaymentSubDues.paid_from, PaymentSubDues.paid_through]
    )

    def __repr__(self):
        return f'{self.date} {self.payor} {self.method} {self.identifier} {self.amount} {self.paid_from}--{self.paid_through}'

class PaymentSubProsphora(PaymentSubMixin, NameAndRangeMixin, db.Model):
    __tablename__      = 'payment_sub_prosphora'
    quantity           = db.Column(db.Integer)
    with_twelve_feasts = db.Column(db.Boolean, default=False, nullable=False)

    @db.declared_attr.directive
    def __table_args__(cls):
        return PaymentSubMixin.__table_args__ + (
            db.ForeignKeyConstraint(
                ['last_name', 'first_name'],
                ['prosphora.last_name', 'prosphora.first_name'],
            ),
        )

    payment   = db.relationship(Payment, back_populates='prosphora')
    membership = db.relationship(Prosphora, back_populates='payments')

    def description(self):
        """Return a formatted description of the prosphora payment range."""
        quantity_str = f"({self.quantity})" 
        feasts_str = " +12 Feasts" if self.with_twelve_feasts else ""
        result = f"Prosphora{quantity_str}{feasts_str}: {super().description()}"
        return result

class PaymentSubMisc(PaymentSubMixin, db.Model):
    __tablename__ = 'payment_sub_misc'
    
    # Additional fields specific to misc payments
    category = db.Column(db.String, db.ForeignKey('payment_sub_misc_category.category', onupdate='CASCADE'), nullable=False)

    # Define relationships
    payment = db.relationship(Payment, back_populates='misc')
    category_info = db.relationship('PaymentSubMiscCategory', backref='payments')

    @db.declared_attr.directive
    def __table_args__(cls):
        return PaymentSubMixin.__table_args__

    def description(self):
        """Return a formatted description of the miscellaneous payment."""
        comment_str = f" ({self.comment})" if self.comment else ""
        result = f"{self.category}{comment_str}"
        return result

    def __repr__(self):
        return f'{self.date} {self.payor} {self.method} {self.identifier} {self.amount} {self.category}'

# Category model
class PaymentSubMiscCategory(db.Model):
    __tablename__ = 'payment_sub_misc_category'
    
    category = db.Column(db.String, primary_key=True)
    ru_category = db.Column(db.String, unique=True)

class YearMonth(db.Model):
    """Model for the yyyy_mm table that stores month-year information in various formats"""
    __tablename__ = 'yyyy_mm'
    
    year_month = db.Column(db.String(7), primary_key=True, nullable=False)
    en_month_year = db.Column(db.String)
    ru_month_year = db.Column(db.String)
    en_mon_yy = db.Column(db.String)
    en_yy = db.Column(db.String)
    en_mon = db.Column(db.String)

    @classmethod
    def get_components(cls, year_month_str):
        """
        Generate all components for a given year_month string.
        
        Args:
            year_month_str: String in format 'YYYY-MM' (e.g., '2024-01')
            
        Returns:
            Named tuple containing (year_month, en_month_year, ru_month_year, en_mon_yy, en_yy, en_mon)
            or None if validation fails
        """
        from collections import namedtuple
        
        # Define the named tuple
        YearMonthComponents = namedtuple('YearMonthComponents', 
                                        ['year_month', 'en_month_year', 'ru_month_year', 
                                         'en_mon_yy', 'en_yy', 'en_mon'])
        
        try:
            # Parse the year and month
            year, month = year_month_str.split('-')
            
            # Validate year is exactly 4 digits
            if not (len(year) == 4 and year.isdigit()):
                return None
                
            year_int = int(year)
            month_int = int(month)
            
            # Validate month is between 1 and 12
            if not (1 <= month_int <= 12):
                return None
            
            # Get the two-digit year
            yy = year[-2:]
            
            # Month names and abbreviations
            month_names = [
                "January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"
            ]
            month_abbrs = [
                "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
                "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"
            ]
            ru_month_names = [
                "январь", "февраль", "март", "апрель", "май", "июнь",
                "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"
            ]
            
            # Get the month name and abbreviation
            # Use try/except to handle potential index errors
            try:
                month_name = month_names[month_int - 1]
                month_abbr = month_abbrs[month_int - 1]
                ru_month_name = ru_month_names[month_int - 1]
            except IndexError:
                return None
            
            # Generate all properties
            en_month_year = f"{month_name} {year}"
            ru_month_year = f"{ru_month_name} {year}"
            en_mon_yy = f"{month_abbr} {yy}"
            en_yy = yy
            en_mon = month_abbr
            
            # Return a named tuple
            return YearMonthComponents(
                year_month=year_month_str,
                en_month_year=en_month_year,
                ru_month_year=ru_month_year,
                en_mon_yy=en_mon_yy,
                en_yy=en_yy,
                en_mon=en_mon
            )
        except (ValueError, IndexError):
            # Handle any parsing errors or index errors
            return None

class RecordSheet(IdentityMixin, db.Model):
    """Model for the record_sheet table that stores record sheet information"""
    __tablename__ = 'record_sheet'
    
    identifier = db.Column(db.String, primary_key=True, nullable=False)
    date = db.Column(db.String, nullable=False)
    description = db.Column(db.String)
    
    # Add payments relationship
    payments = db.relationship(
        'Payment',
        back_populates='record_sheet',
        order_by='Payment.payor.asc(), Payment.date.desc()'
    )

    def __repr__(self):
        return f'RecordSheet({self.identifier}, {self.date}, {self.description})'

def find_member(first_name, last_name):
    return db.session.execute(
            db.select(Card).filter(
                Card.i_first_name==first_name, Card.i_last_name==last_name
                )).scalar()

def find_prosphora(first_name, last_name):
    return db.session.execute(
            db.select(Prosphora).filter(
                Prosphora.i_first_name==first_name, Prosphora.i_last_name==last_name
                )).scalar()

def find_person(first_name, last_name):
    return db.session.execute(
            db.select(Person).filter(
                Person.i_first==first_name, Person.i_last==last_name
                )).scalar()

def find_marriage(first_name, last_name):
    return db.session.execute(
            db.select(Marriage).filter(
                db.or_(
                    db.and_(Marriage.i_husband_first == first_name, Marriage.i_husband_last == last_name),
                    db.and_(Marriage.i_wife_first == first_name, Marriage.i_wife_last == last_name)
                    ))).scalar()

def find_active_marriage(h_first, h_last, w_first, w_last):
    return db.session.execute(
            db.select(Marriage).filter(
                db.and_(
                    Marriage.i_husband_first == h_first,
                    Marriage.i_husband_last == h_last,
                    Marriage.i_wife_first == w_first,
                    Marriage.i_wife_last == w_last
                    ))).scalar()

def find_active_marriage_of_husband(first_name, last_name):
    return db.session.execute(
            db.select(Marriage).filter(
                db.and_(
                    Marriage.i_husband_first == first_name,
                    Marriage.i_husband_last == last_name
                    ))).scalar()

def find_active_marriage_of_wife(first_name, last_name):
    return db.session.execute(
            db.select(Marriage).filter(
                db.and_(
                    Marriage.i_wife_first == first_name,
                    Marriage.i_wife_last == last_name
                    ))).scalar()

def find_sub_dues_payments(fragment):
    return _find_sub_payments(fragment, PaymentSubDues)

def find_sub_prosphora_payments(fragment):
    return _find_sub_payments(fragment, PaymentSubProsphora)

def _find_sub_payments(fragment, model):
    search_term = f'%{fragment.lower()}%'
    return db.session.scalars(
        db.select(model).filter(
            db.or_(
                model.payor.like(search_term),
                model.date.like(search_term),
                model.method.like(search_term),
                model.identifier.like(search_term),
                model.amount.cast(db.String).like(search_term),
                model.last_name.like(search_term),
                model.first_name.like(search_term),
                model.paid_from.like(search_term),
                model.paid_through.like(search_term),
                model.comment.like(search_term)
            ))
        .order_by(
            model.paid_from.desc(),
            model.paid_through.desc(),
        )).all()

def dues_range_containing_date(date, first_name, last_name):
    return _range_containing_date(PaymentSubDues, date, first_name, last_name)

def prosphora_range_containing_date(date, first_name, last_name):
    return _range_containing_date(PaymentSubProsphora, date, first_name, last_name)

def _range_containing_date(model, date, first_name, last_name):
    return db.session.execute(
        db.select(model).filter(
            db.and_(
                model.last_name == func.coalesce(last_name, ''),
                model.first_name == func.coalesce(first_name, ''),
                model.paid_from <= date,
                date <= model.paid_through,
            ))).scalar()

def find_all_payments(fragment=None):
    search_conditions = []
    if fragment:
        search_term = f'%{fragment.lower()}%'
        search_conditions = [
            db.or_(
                Payment.comment.like(search_term),
                PaymentSubDues.payor.like(search_term),
                PaymentSubDues.date.like(search_term),
                PaymentSubDues.method.like(search_term),
                PaymentSubDues.identifier.like(search_term),
                PaymentSubDues.amount.cast(db.String).like(search_term),
                PaymentSubDues.comment.like(search_term),
                PaymentSubDues.last_name.like(search_term),
                PaymentSubDues.first_name.like(search_term),
                PaymentSubDues.paid_from.like(search_term),
                PaymentSubDues.paid_through.like(search_term)
            )
        ]

    dues_subq = (
        db.select(Payment.payor, Payment.date, Payment.method, Payment.identifier)
        .join(
            PaymentSubDues,
            db.and_(
                Payment.payor == PaymentSubDues.payor,
                Payment.date == PaymentSubDues.date,
                Payment.method == PaymentSubDues.method,
                db.or_(
                    db.and_(Payment.identifier == PaymentSubDues.identifier),
                    db.and_(Payment.identifier.is_(None), PaymentSubDues.identifier.is_(None))
                )
            )
        )
        .filter(*search_conditions)
    ).subquery()
    
    if fragment:
        search_conditions = [
            db.or_(
                PaymentSubProsphora.payor.like(search_term),
                PaymentSubProsphora.date.like(search_term),
                PaymentSubProsphora.method.like(search_term),
                PaymentSubProsphora.identifier.like(search_term),
                PaymentSubProsphora.amount.cast(db.String).like(search_term),
                PaymentSubProsphora.comment.like(search_term),
                PaymentSubProsphora.last_name.like(search_term),
                PaymentSubProsphora.first_name.like(search_term),
                PaymentSubProsphora.paid_from.like(search_term),
                PaymentSubProsphora.paid_through.like(search_term)
            )
        ]

    prosphora_subq = (
        db.select(Payment.payor, Payment.date, Payment.method, Payment.identifier)
        .join(
            PaymentSubProsphora,
            db.and_(
                Payment.payor == PaymentSubProsphora.payor,
                Payment.date == PaymentSubProsphora.date,
                Payment.method == PaymentSubProsphora.method,
                db.or_(
                    db.and_(Payment.identifier == PaymentSubProsphora.identifier),
                    db.and_(Payment.identifier.is_(None), PaymentSubProsphora.identifier.is_(None))
                )
            )
        )
        .filter(*search_conditions)
    ).subquery()
    
    if fragment:
        search_conditions = [
            db.or_(
                PaymentSubMisc.payor.like(search_term),
                PaymentSubMisc.date.like(search_term),
                PaymentSubMisc.method.like(search_term),
                PaymentSubMisc.identifier.like(search_term),
                PaymentSubMisc.amount.cast(db.String).like(search_term),
                PaymentSubMisc.comment.like(search_term),
                PaymentSubMisc.category.like(search_term)
            )
        ]

    misc_subq = (
        db.select(Payment.payor, Payment.date, Payment.method, Payment.identifier)
        .join(
            PaymentSubMisc,
            db.and_(
                Payment.payor == PaymentSubMisc.payor,
                Payment.date == PaymentSubMisc.date,
                Payment.method == PaymentSubMisc.method,
                db.or_(
                    db.and_(Payment.identifier == PaymentSubMisc.identifier),
                    db.and_(Payment.identifier.is_(None), PaymentSubMisc.identifier.is_(None))
                )
            )
        )
        .filter(*search_conditions)
    ).subquery()

    # Union all subqueries
    union_subq = (
        db.union_all(
            dues_subq.select(),
            prosphora_subq.select(),
            misc_subq.select()
        )
    ).subquery()

    # Select all payments from the union subquery, ensuring uniqueness
    query = (
        db.select(Payment)
        .join(
            union_subq,
            db.and_(
                Payment.payor == union_subq.c.payor,
                Payment.date == union_subq.c.date,
                Payment.method == union_subq.c.method,
                db.or_(
                    db.and_(Payment.identifier == union_subq.c.identifier),
                    db.and_(Payment.identifier.is_(None), union_subq.c.identifier.is_(None))
                )
            )
        )
        .distinct()
        .order_by(Payment.date.desc())
    )

    logger.debug(f"Query: {query}")

    return db.session.scalars(query).all()

# results = find_all_payments()
# for payment in results:
#     print(f"Payment {payment.payor} on {payment.date}")

def find_record_sheets(search_term):
    """Search record sheets case-insensitively by identifier, date, or description,
    and also search through associated payments including Date, Payor, Identifier, Method, Amount"""
    if not search_term:
        return []
    
    search_pattern = f'%{search_term}%'
    
    # Create a subquery to find payments matching the search term
    payment_subq = (
        db.select(Payment.record_id)
        .filter(
            db.or_(
                func.lower(Payment.date).like(func.lower(search_pattern)),
                func.lower(Payment.payor).like(func.lower(search_pattern)),
                func.lower(Payment.identifier).like(func.lower(search_pattern)),
                func.lower(Payment.method).like(func.lower(search_pattern)),
                Payment.amount.cast(db.String).like(search_pattern)
            )
        )
        .distinct()
    ).subquery()
    
    # Main query that combines record sheet search with payment search
    return db.session.scalars(
        db.select(RecordSheet).filter(
            db.or_(
                func.lower(RecordSheet.identifier).like(func.lower(search_pattern)),
                func.lower(RecordSheet.date).like(func.lower(search_pattern)),
                func.lower(RecordSheet.description).like(func.lower(search_pattern)),
                RecordSheet.identifier.in_(payment_subq)
            )
        ).order_by(RecordSheet.date.desc())
    ).all()

def find_payments_by_record_id(record_id):
    """
    Find all payments associated with a specific record sheet, ordered by payment method section and payor.
    
    Args:
        record_id (str): The record sheet identifier to search for
        
    Returns:
        List[Payment]: List of payments ordered by PaymentMethod.section and Payment.payor
    """
    return db.session.scalars(
        db.select(Payment)
        .join(PaymentMethod)
        .filter(Payment.record_id == record_id)
        .order_by(PaymentMethod.section, Payment.payor)
    ).all()

def delete_record_sheet(record_id):
    """
    Delete a record sheet and update its associated payments.
    
    This function:
    1. Updates all associated payments by setting their record_id to '9999-12-31'
    2. Deletes the record sheet object
    
    Args:
        record_id (str): The identifier of the record sheet to delete
        
    Returns:
        bool: True if deletion was successful, False if record sheet not found
    """
    # Find the record sheet
    record_sheet = db.session.get(RecordSheet, record_id)
    if not record_sheet:
        return False
    
    try:
        # Update all associated payments
        db.session.execute(
            db.update(Payment)
            .where(Payment.record_id == record_id)
            .values(record_id='9999-12-31')
        )
        
        # Delete the record sheet
        db.session.delete(record_sheet)
        db.session.commit()
        return True
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting record sheet {record_id}: {str(e)}")
        raise

