#include "firebase_firestore_native.h"

#include <cstdint>
#include <unordered_set>
#include <utility>
#include <vector>

#include <godot_cpp/core/class_db.hpp>

#include "../core/firebase_app_native.h"
#include "firestore_validation.h"
#include "value_convert.h"

using firebase::Future;
using firebase::firestore::AggregateQuerySnapshot;
using firebase::firestore::AggregateSource;
using firebase::firestore::DocumentReference;
using firebase::firestore::DocumentSnapshot;
using firebase::firestore::FieldValue;
using firebase::firestore::MapFieldValue;
using firebase::firestore::Query;
using firebase::firestore::QuerySnapshot;
using firebase::firestore::SetOptions;
using firebase::firestore::Source;
using firebase::firestore::MetadataChanges;
using firebase::firestore::WriteBatch;
using godot::Array;
using godot::D_METHOD;
using godot::Dictionary;
using godot::String;
using godot::Variant;

namespace godot_firebase {

using namespace firestore_validation;

namespace {

Outcome invalid(const String &p_reason) {
	return Outcome::failure(kInvalidArgument, p_reason);
}

bool parse_source(const String &p_source, Source &r_source) {
	if (p_source == "default") {
		r_source = Source::kDefault;
	} else if (p_source == "cache") {
		r_source = Source::kCache;
	} else if (p_source == "server") {
		r_source = Source::kServer;
	} else {
		return false;
	}
	return true;
}

// Only build_query() calls this, after validate_query(): just the value conversion can fail here.
String add_filter(const Array &p_filter, Query &r_query) {
	const std::string field = to_std(p_filter[0]);
	const String op = p_filter[1];
	if (is_list_op(op)) {
		std::vector<FieldValue> values;
		const String reason = to_query_values(r_query.firestore(), p_filter[2], values);
		if (!reason.is_empty()) {
			return reason;
		}
		r_query = op == "in" ? r_query.WhereIn(field, values) : op == "not-in" ? r_query.WhereNotIn(field, values) : r_query.WhereArrayContainsAny(field, values);
		return String();
	}
	FieldValue value;
	const String reason = to_query_value(r_query.firestore(), p_filter[2], value);
	if (!reason.is_empty()) {
		return reason;
	}
	if (op == "==") {
		r_query = r_query.WhereEqualTo(field, value);
	} else if (op == "!=") {
		r_query = r_query.WhereNotEqualTo(field, value);
	} else if (op == "<") {
		r_query = r_query.WhereLessThan(field, value);
	} else if (op == "<=") {
		r_query = r_query.WhereLessThanOrEqualTo(field, value);
	} else if (op == ">") {
		r_query = r_query.WhereGreaterThan(field, value);
	} else if (op == ">=") {
		r_query = r_query.WhereGreaterThanOrEqualTo(field, value);
	} else { // array-contains
		r_query = r_query.WhereArrayContains(field, value);
	}
	return String();
}

// Cursors come after the orders: the SDK aborts on OrderBy() after StartAt() or EndAt().
String add_cursor(const Dictionary &p_cursor, Query &r_query) {
	for (const char *key : kCursorKeys) {
		if (!p_cursor.has(key)) {
			continue;
		}
		const Array items = p_cursor[key];
		std::vector<FieldValue> values;
		values.reserve(static_cast<size_t>(items.size()));
		for (int64_t i = 0; i < items.size(); i++) {
			FieldValue value;
			const String reason = to_query_value(r_query.firestore(), items[i], value);
			if (!reason.is_empty()) {
				return String(key) + ": " + reason;
			}
			values.push_back(value);
		}
		const String name = key;
		r_query = name == "start_at" ? r_query.StartAt(values) : name == "start_after" ? r_query.StartAfter(values) : name == "end_at" ? r_query.EndAt(values) : r_query.EndBefore(values);
	}
	return String();
}

String build_query(Query &r_query, const Array &p_filters, const Array &p_order_by, int64_t p_limit, const Dictionary &p_cursor) {
	const String validation = validate_query(p_filters, p_order_by, p_limit, p_cursor);
	if (!validation.is_empty()) {
		return validation;
	}
	for (int64_t i = 0; i < p_filters.size(); i++) {
		const String reason = add_filter(p_filters[i], r_query);
		if (!reason.is_empty()) {
			return reason;
		}
	}
	for (int64_t i = 0; i < p_order_by.size(); i++) {
		const Array order = p_order_by[i];
		const bool descending = String(order[1]) == "desc";
		r_query = r_query.OrderBy(to_std(order[0]), descending ? Query::Direction::kDescending : Query::Direction::kAscending);
	}
	if (p_limit > 0) {
		r_query = r_query.Limit(static_cast<int32_t>(p_limit));
	}
	return add_cursor(p_cursor, r_query);
}

// Builds the query, or returns why it is invalid; `p_db` must be initialized.
String to_query(firebase::firestore::Firestore *p_db, const String &p_collection, const Array &p_filters, const Array &p_order_by, int64_t p_limit, const Dictionary &p_cursor, Query &r_query) {
	if (!is_collection_path(p_collection)) {
		return "not a collection path: " + p_collection;
	}
	r_query = p_db->Collection(to_std(p_collection));
	return build_query(r_query, p_filters, p_order_by, p_limit, p_cursor);
}

// {documents, metadata}
Dictionary to_query_snapshot(const QuerySnapshot &p_snapshot) {
	Array documents;
	for (const DocumentSnapshot &document : p_snapshot.documents()) {
		documents.push_back(to_snapshot(document));
	}
	Dictionary result;
	result["documents"] = documents;
	result["metadata"] = to_metadata(p_snapshot.metadata());
	return result;
}

String add_batch_op(firebase::firestore::Firestore *p_db, const Variant &p_op, WriteBatch &r_batch) {
	if (p_op.get_type() != Variant::DICTIONARY) {
		return "batch op must be a dictionary";
	}
	const Dictionary op = p_op;
	const Variant path = op.get("path", Variant());
	if (!is_string(path) || !is_document_path(path)) {
		return "batch op needs a document path";
	}
	const Variant kind = op.get("op", Variant());
	if (!is_string(kind) || (String(kind) != "set" && String(kind) != "update" && String(kind) != "delete")) {
		return "unknown batch op";
	}
	const DocumentReference document = p_db->Document(to_std(path));
	if (String(kind) == "delete") {
		r_batch.Delete(document);
		return String();
	}
	const Variant data = op.get("data", Variant());
	if (data.get_type() != Variant::DICTIONARY) {
		return "batch " + String(kind) + " needs data";
	}
	MapFieldValue fields;
	if (String(kind) == "update") {
		const String reason = to_update_field_value(p_db, data, fields);
		if (!reason.is_empty()) {
			return reason;
		}
		r_batch.Update(document, fields);
		return String();
	}
	const Variant merge = op.get("merge", false);
	if (merge.get_type() != Variant::BOOL) {
		return "batch merge must be a bool";
	}
	const String reason = to_map_field_value(p_db, data, merge, fields);
	if (!reason.is_empty()) {
		return reason;
	}
	r_batch.Set(document, fields, bool(merge) ? SetOptions::Merge() : SetOptions());
	return String();
}

} // namespace

namespace {
std::unordered_set<FirebaseFirestoreNative *> active_modules;
// Every wrapper shares one Firestore, whose settings the SDK accepts only before
// its first use; changing them later stops the process.
firebase::firestore::Firestore *configured_firestore = nullptr;
std::string configured_emulator;
}

FirebaseFirestoreNative::FirebaseFirestoreNative() {
	active_modules.insert(this);
}

FirebaseFirestoreNative::~FirebaseFirestoreNative() {
	remove_all_listeners();
	active_modules.erase(this);
}

void FirebaseFirestoreNative::shutdown_all() {
	// Listener registrations and the Firestore instance belong to the App.
	for (FirebaseFirestoreNative *module : active_modules) {
		module->remove_all_listeners();
		module->db = nullptr;
	}
	configured_firestore = nullptr;
	configured_emulator.clear();
}

void FirebaseFirestoreNative::remove_all_listeners() {
	for (auto &listener : listeners) {
		listener.second.Remove();
	}
	listeners.clear();
}

godot::Error FirebaseFirestoreNative::initialize(const String &p_emulator_host) {
	if (db) {
		return godot::ERR_ALREADY_IN_USE;
	}
	std::string emulator_host;
	int emulator_port = 0;
	if (!parse_emulator_host(p_emulator_host, emulator_host, emulator_port)) {
		return godot::ERR_INVALID_PARAMETER;
	}
	firebase::App *app = FirebaseAppNative::get_app();
	if (app == nullptr) {
		return godot::ERR_UNCONFIGURED;
	}
	firebase::InitResult result = firebase::kInitResultSuccess;
	db = firebase::firestore::Firestore::GetInstance(app, &result);
	if (db == nullptr || result != firebase::kInitResultSuccess) {
		db = nullptr;
		return godot::ERR_CANT_CREATE;
	}
	const std::string emulator = to_std(p_emulator_host);
	if (configured_firestore == db) {
		if (configured_emulator != emulator) {
			db = nullptr;
			return godot::ERR_ALREADY_IN_USE;
		}
		return godot::OK;
	}
	if (!emulator.empty()) {
		firebase::firestore::Settings settings = db->settings();
		settings.set_host(emulator);
		settings.set_ssl_enabled(false);
		db->set_settings(settings);
	}
	configured_firestore = db;
	configured_emulator = emulator;
	return godot::OK;
}

int64_t FirebaseFirestoreNative::start_with_document(const String &p_path, const std::function<void(DocumentReference, Completion)> &p_request) {
	return start([this, &p_path, &p_request](Completion done) {
		if (db == nullptr) {
			done(Outcome::failure(kUnavailable, "FirebaseFirestoreNative is not initialized"));
		} else if (!is_document_path(p_path)) {
			done(invalid("not a document path: " + p_path));
		} else {
			p_request(db->Document(to_std(p_path)), std::move(done));
		}
	});
}

int64_t FirebaseFirestoreNative::get_doc(const String &p_path, const String &p_source) {
	return start_with_document(p_path, [&p_source](DocumentReference document, Completion done) {
		Source source;
		if (!parse_source(p_source, source)) {
			done(invalid("source must be default, cache, or server"));
			return;
		}
		complete_when_done(document.Get(source), std::move(done), [](const Future<DocumentSnapshot> &future) {
			return Variant(to_snapshot(*future.result()));
		});
	});
}

int64_t FirebaseFirestoreNative::set_doc(const String &p_path, const Dictionary &p_data, bool p_merge) {
	return start_with_document(p_path, [&p_data, p_merge](DocumentReference document, Completion done) {
		MapFieldValue fields;
		const String reason = to_map_field_value(document.firestore(), p_data, p_merge, fields);
		if (!reason.is_empty()) {
			done(invalid(reason));
			return;
		}
		complete_when_done(document.Set(fields, p_merge ? SetOptions::Merge() : SetOptions()), std::move(done));
	});
}

int64_t FirebaseFirestoreNative::update_doc(const String &p_path, const Dictionary &p_data) {
	return start_with_document(p_path, [&p_data](DocumentReference document, Completion done) {
		MapFieldValue fields;
		const String reason = to_update_field_value(document.firestore(), p_data, fields);
		if (!reason.is_empty()) {
			done(invalid(reason));
			return;
		}
		complete_when_done(document.Update(fields), std::move(done));
	});
}

int64_t FirebaseFirestoreNative::delete_doc(const String &p_path) {
	return start_with_document(p_path, [](DocumentReference document, Completion done) {
		complete_when_done(document.Delete(), std::move(done));
	});
}

int64_t FirebaseFirestoreNative::run_query(const String &p_collection, const Array &p_filters, const Array &p_order_by, int64_t p_limit, const String &p_source, const Dictionary &p_cursor) {
	return start_query(p_collection, p_filters, p_order_by, p_limit, p_source, p_cursor, false);
}

int64_t FirebaseFirestoreNative::run_query_snapshot(const String &p_collection, const Array &p_filters, const Array &p_order_by, int64_t p_limit, const String &p_source, const Dictionary &p_cursor) {
	return start_query(p_collection, p_filters, p_order_by, p_limit, p_source, p_cursor, true);
}

int64_t FirebaseFirestoreNative::run_count(const String &p_collection, const Array &p_filters) {
	return start([&](Completion done) {
		if (db == nullptr) {
			done(Outcome::failure(kUnavailable, "FirebaseFirestoreNative is not initialized"));
			return;
		}
		Query query;
		const String reason = to_query(db, p_collection, p_filters, Array(), 0, Dictionary(), query);
		if (!reason.is_empty()) {
			done(invalid(reason));
			return;
		}
		complete_when_done(query.Count().Get(AggregateSource::kServer), std::move(done), [](const Future<AggregateQuerySnapshot> &future) {
			return Variant(future.result()->count());
		});
	});
}

int64_t FirebaseFirestoreNative::set_network_enabled(bool p_enabled) {
	return start([this, p_enabled](Completion done) {
		if (db == nullptr) {
			done(Outcome::failure(kUnavailable, "FirebaseFirestoreNative is not initialized"));
			return;
		}
		complete_when_done(p_enabled ? db->EnableNetwork() : db->DisableNetwork(), std::move(done));
	});
}

int64_t FirebaseFirestoreNative::wait_pending_writes() {
	return start([this](Completion done) {
		if (db == nullptr) {
			done(Outcome::failure(kUnavailable, "FirebaseFirestoreNative is not initialized"));
			return;
		}
		// Firebase owns the persisted queue, current-user scope and cancellation.
		complete_when_done(db->WaitForPendingWrites(), std::move(done));
	});
}

int64_t FirebaseFirestoreNative::start_query(const String &p_collection, const Array &p_filters, const Array &p_order_by, int64_t p_limit, const String &p_source, const Dictionary &p_cursor, bool p_with_metadata) {
	return start([&](Completion done) {
		if (db == nullptr) {
			done(Outcome::failure(kUnavailable, "FirebaseFirestoreNative is not initialized"));
			return;
		}
		Source source;
		if (!parse_source(p_source, source)) {
			done(invalid("source must be default, cache, or server"));
			return;
		}
		Query query;
		const String reason = to_query(db, p_collection, p_filters, p_order_by, p_limit, p_cursor, query);
		if (!reason.is_empty()) {
			done(invalid(reason));
			return;
		}
		complete_when_done(query.Get(source), std::move(done), [p_with_metadata](const Future<QuerySnapshot> &future) {
			const Dictionary result = to_query_snapshot(*future.result());
			return p_with_metadata ? Variant(result) : result["documents"];
		});
	});
}

int64_t FirebaseFirestoreNative::commit_batch(const Array &p_ops) {
	return start([&](Completion done) {
		if (db == nullptr) {
			done(Outcome::failure(kUnavailable, "FirebaseFirestoreNative is not initialized"));
			return;
		}
		WriteBatch batch = db->batch();
		for (int64_t i = 0; i < p_ops.size(); i++) {
			const String reason = add_batch_op(db, p_ops[i], batch);
			if (!reason.is_empty()) {
				done(invalid(reason));
				return;
			}
		}
		complete_when_done(batch.Commit(), std::move(done));
	});
}

int64_t FirebaseFirestoreNative::listen_doc(const String &p_path, bool p_include_metadata_changes) {
	if (db == nullptr || !is_document_path(p_path)) {
		return 0;
	}
	const int64_t id = ++next_listener_id;
	const uint64_t object_id = get_instance_id();
	listeners[id] = db->Document(to_std(p_path)).AddSnapshotListener(
			p_include_metadata_changes ? MetadataChanges::kInclude : MetadataChanges::kExclude,
			[object_id, id](const DocumentSnapshot &snapshot, firebase::firestore::Error error, const std::string &message) {
				const bool ok = error == firebase::firestore::kErrorOk;
				const Array args = Array::make(id, ok, ok ? to_snapshot(snapshot) : Dictionary(), static_cast<int>(error), to_godot(message));
				emit_deferred_to(object_id, "document_changed", args);
			});
	return id;
}

int64_t FirebaseFirestoreNative::listen_query(const String &p_collection, const Array &p_filters, const Array &p_order_by, int64_t p_limit, const Dictionary &p_cursor, bool p_include_metadata_changes) {
	Query query;
	if (db == nullptr || !to_query(db, p_collection, p_filters, p_order_by, p_limit, p_cursor, query).is_empty()) {
		return 0;
	}
	const int64_t id = ++next_listener_id;
	const uint64_t object_id = get_instance_id();
	listeners[id] = query.AddSnapshotListener(
			p_include_metadata_changes ? MetadataChanges::kInclude : MetadataChanges::kExclude,
			[object_id, id](const QuerySnapshot &snapshot, firebase::firestore::Error error, const std::string &message) {
				const bool ok = error == firebase::firestore::kErrorOk;
				const Array args = Array::make(id, ok, ok ? to_query_snapshot(snapshot) : Dictionary(), static_cast<int>(error), to_godot(message));
				emit_deferred_to(object_id, "query_changed", args);
			});
	return id;
}

void FirebaseFirestoreNative::remove_listener(int64_t p_id) {
	auto listener = listeners.find(p_id);
	if (listener != listeners.end()) {
		listener->second.Remove();
		listeners.erase(listener);
	}
}

void FirebaseFirestoreNative::_bind_methods() {
	godot::ClassDB::bind_method(D_METHOD("initialize", "emulator_host"), &FirebaseFirestoreNative::initialize, DEFVAL(""));
	godot::ClassDB::bind_method(D_METHOD("get_doc", "path", "source"), &FirebaseFirestoreNative::get_doc, DEFVAL("default"));
	godot::ClassDB::bind_method(D_METHOD("set_doc", "path", "data", "merge"), &FirebaseFirestoreNative::set_doc);
	godot::ClassDB::bind_method(D_METHOD("update_doc", "path", "data"), &FirebaseFirestoreNative::update_doc);
	godot::ClassDB::bind_method(D_METHOD("delete_doc", "path"), &FirebaseFirestoreNative::delete_doc);
	godot::ClassDB::bind_method(D_METHOD("run_query", "collection_path", "filters", "order_by", "limit", "source", "cursor"), &FirebaseFirestoreNative::run_query, DEFVAL("default"), DEFVAL(Dictionary()));
	godot::ClassDB::bind_method(D_METHOD("run_query_snapshot", "collection_path", "filters", "order_by", "limit", "source", "cursor"), &FirebaseFirestoreNative::run_query_snapshot, DEFVAL("default"), DEFVAL(Dictionary()));
	godot::ClassDB::bind_method(D_METHOD("run_count", "collection_path", "filters"), &FirebaseFirestoreNative::run_count);
	godot::ClassDB::bind_method(D_METHOD("set_network_enabled", "enabled"), &FirebaseFirestoreNative::set_network_enabled);
	godot::ClassDB::bind_method(D_METHOD("wait_pending_writes"), &FirebaseFirestoreNative::wait_pending_writes);
	godot::ClassDB::bind_method(D_METHOD("commit_batch", "ops"), &FirebaseFirestoreNative::commit_batch);
	godot::ClassDB::bind_method(D_METHOD("listen_doc", "path", "include_metadata_changes"), &FirebaseFirestoreNative::listen_doc, DEFVAL(false));
	godot::ClassDB::bind_method(D_METHOD("listen_query", "collection_path", "filters", "order_by", "limit", "cursor", "include_metadata_changes"), &FirebaseFirestoreNative::listen_query, DEFVAL(Dictionary()), DEFVAL(false));
	godot::ClassDB::bind_method(D_METHOD("remove_listener", "id"), &FirebaseFirestoreNative::remove_listener);
	for (const char *signal : { "document_changed", "query_changed" }) {
		ADD_SIGNAL(godot::MethodInfo(signal,
				godot::PropertyInfo(Variant::INT, "listener_id"), godot::PropertyInfo(Variant::BOOL, "ok"),
				godot::PropertyInfo(Variant::DICTIONARY, "snapshot"), godot::PropertyInfo(Variant::INT, "error_code"),
				godot::PropertyInfo(Variant::STRING, "error_message")));
	}
}

} // namespace godot_firebase
