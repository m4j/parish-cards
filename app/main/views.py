from flask import render_template, abort, session, redirect, url_for, flash, jsonify, request
import uuid
from .. import stjb
from .. import db
from .. import member as m
from .. import prosphora as p
from . import main
from ..models import Person
from .forms import SearchForm, ProsphoraForm, PersonForm, PersonEditForm

@main.route('/', methods=['GET', 'POST'])
def index():
    return _directory(
            redirect_url=url_for('.index'),
            entity=m.Member,
            template='index.html',
            member_url='.member',
            edit_url='')

@main.route('/books', methods=['GET', 'POST'])
def books():
    return _directory(
            redirect_url=url_for('.books'),
            entity=p.Member,
            template='books.html',
            member_url='.book',
            edit_url='.book_edit')

@main.route('/people', methods=['GET', 'POST'])
def people():
    return _directory(
            redirect_url=url_for('.people'),
            entity=Person,
            template='people.html',
            member_url='',
            edit_url='.person_edit')

def _directory(redirect_url, member_url, entity, template, edit_url):
    form = SearchForm()
    members = []
    if form.validate_on_submit():
        session['search_term'] = form.search_term.data
        return redirect(redirect_url)
    search_term = session.get('search_term')
    if search_term:
        form.search_term.data = search_term
        members = entity.find_all_by_name(search_term)
        if len(members) == 0:
            flash('Nothing found, please try again')
    return render_template(
            template,
            form=form,
            members=members,
            member_url=member_url,
            edit_url=edit_url)

@main.route('/member/<guid>')
def member(guid):
    expand_payments = 'yes' if request.args.get('expand_payments', 'no') == 'yes' else 'no'
    entity = m.Member.find_by_guid(guid)
    if not entity:
        abort(404)
    spouse_card = entity.row.person.spouse.card if entity.row.person.spouse else None
    if spouse_card:
        spouse = m.Member(row=spouse_card)
    else:
        spouse = None
    return render_template('member.html',
        member=entity,
        spouse=spouse,
        expand_payments=expand_payments,
        redirect='.member')

@main.route('/book/<guid>')
def book(guid):
    expand_payments = 'yes' if request.args.get('expand_payments', 'no') == 'yes' else 'no'
    entity = p.Member.find_by_guid(guid)
    if not entity:
        abort(404)
    return render_template('member.html',
        member=entity,
        expand_payments=expand_payments,
        redirect_url=url_for('.book', guid=guid, expand_payments='yes'))

@main.route('/book/edit', methods=['GET', 'POST'])
@main.route('/book/edit/<guid>', methods=['GET', 'POST'])
def book_edit(guid=None):
    form = ProsphoraForm()
    form.original_guid = uuid.UUID(guid) if guid else None

    if form.validate_on_submit():
        if form.save(guid):
            flash('Prosphora entry successfully updated.')
            return redirect(url_for('.books'))
        else:
            flash('Error updating prosphora entry.', 'error')
    if not form.save_changes.data and guid:
        form = ProsphoraForm.load(guid)
    if not form:
        abort(404)
    return render_template('main/edit_prosphora.html', form=form)

@main.route('/person/edit', methods=['GET', 'POST'])
@main.route('/person/edit/<guid>', methods=['GET', 'POST'])
def person_edit(guid=None):
    if guid is None:
        person = None
        spouse = None
        form = PersonForm(request.form) if request.method == 'POST' else PersonForm()
        if request.method == 'POST' and form.validate() and form.save_changes.data:
            if form.save(None):
                flash('Person successfully created.')
                return redirect(url_for('.people'))
            flash('Error creating person.', 'error')
    else:
        person = db.session.scalars(
            db.select(Person).filter_by(guid=uuid.UUID(guid))
        ).first()
        if not person:
            abort(404)
        spouse = person.spouse
        if spouse:
            if request.method == 'POST':
                form = PersonEditForm(request.form)
                if form.save_changes.data and form.validate():
                    if form.save(guid):
                        flash('Person and spouse successfully updated.')
                        return redirect(url_for('.people'))
                    flash('Error updating.', 'error')
            else:
                form = PersonEditForm.load(guid, person, spouse)
        else:
            if request.method == 'POST':
                form = PersonForm(request.form)
                form.original_guid = person.guid
                if form.save_changes.data and form.validate():
                    if form.save(guid):
                        flash('Person successfully updated.')
                        return redirect(url_for('.people'))
                    flash('Error updating person.', 'error')
            else:
                form = PersonForm.load(guid)
            if not form:
                abort(404)

    return render_template(
        'main/edit_person.html',
        form=form,
        person=person,
        spouse=spouse,
    )

@main.route('/search_people')
def search_people():
    """Search for people by name and return JSON results"""
    query = request.args.get('q', '')
    if not query:
        return jsonify([])
    
    # Build the query
    q = db.select(Person)
    if query:
        q = q.filter(
            Person.last.ilike(f'%{query}%') |
            Person.first.ilike(f'%{query}%')
        )
    people = db.session.scalars(q.order_by(Person.last, Person.first).limit(10)).all()
    return jsonify([{'value': person.full_name(), 'text': person.full_name()} for person in people])