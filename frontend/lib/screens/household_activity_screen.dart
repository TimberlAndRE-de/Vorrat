import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:intl/intl.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';
import 'consumption_history_screen.dart';

const activityKinds = [
  'photo_added', 'photo_removed',
  'stock_added',
  'stock_consumed',
  'stock_discarded',
  'stock_deleted',
  'stock_corrected',
  'stock_expiry_changed',
  'stock_moved',
  'stock_updated',
  'stock_restored',
  'stock_reassigned',
  'shopping_added',
  'shopping_removed',
  'shopping_completed',
  'shopping_reopened',
  'shopping_updated',
  'product_added',
  'product_updated',
  'product_deleted',
  'product_merged',
];

String activityLabel(AppLocalizations l10n, String kind) => switch (kind) {
  'photo_added' => l10n.activityPhotoAdded,
  'photo_removed' => l10n.activityPhotoRemoved,
  'stock_added' => l10n.activityStockAdded,
  'stock_consumed' => l10n.activityStockConsumed,
  'stock_discarded' => l10n.activityStockDiscarded,
  'stock_deleted' => l10n.activityStockDeleted,
  'stock_corrected' => l10n.activityStockCorrected,
  'stock_expiry_changed' => l10n.activityExpiryChanged,
  'stock_moved' => l10n.activityStockMoved,
  'stock_updated' => l10n.activityStockUpdated,
  'stock_restored' => l10n.activityStockRestored,
  'stock_reassigned' => l10n.activityStockReassigned,
  'shopping_added' => l10n.activityShoppingAdded,
  'shopping_removed' => l10n.activityShoppingRemoved,
  'shopping_completed' => l10n.activityShoppingCompleted,
  'shopping_reopened' => l10n.activityShoppingReopened,
  'shopping_updated' => l10n.activityShoppingUpdated,
  'product_added' => l10n.activityProductAdded,
  'product_updated' => l10n.activityProductUpdated,
  'product_deleted' => l10n.activityProductDeleted,
  'product_merged' => l10n.activityProductMerged,
  _ => l10n.familyActivity,
};

class HouseholdActivityScreen extends StatefulWidget {
  const HouseholdActivityScreen({super.key});
  @override
  State<HouseholdActivityScreen> createState() =>
      _HouseholdActivityScreenState();
}

class _HouseholdActivityScreenState extends State<HouseholdActivityScreen> {
  List<Map<String, dynamic>> _items = [], _actors = [], _products = [];
  String? _actor, _kind, _cursor;
  String? _product;
  bool _loading = true, _failed = false;
  int _request = 0, _optionRequest = 0;
  String _actorSearch = '', _productSearch = '';
  bool _optionsFailed = false;
  @override
  void initState() {
    super.initState();
    _load();
    _options();
  }

  Future<void> _options() async {
    final request = ++_optionRequest;
    final api = context.read<ApiClient>(),
        identity = context.read<ApiClient>().identityVersion;
    try {
      final values = await Future.wait([
        api.activityOptions('actors', search: _actorSearch),
        api.activityOptions('products', search: _productSearch),
      ]);
      if (mounted &&
          identity == api.identityVersion &&
          request == _optionRequest) {
        setState(() {
          _optionsFailed = false;
          _actors = values[0];
          _products = values[1];
        });
      }
    } catch (_) {
      if (mounted && request == _optionRequest) {
        setState(() => _optionsFailed = true);
      }
    }
  }

  Future<void> _load({bool more = false}) async {
    final request = ++_request;
    final api = context.read<ApiClient>(),
        identity = context.read<ApiClient>().identityVersion;
    setState(() {
      _loading = true;
      _failed = false;
      if (!more) _items = [];
    });
    try {
      final page = await api.householdActivity(
        cursor: more ? _cursor : null,
        actor: _actor,
        kind: _kind,
        product: _product,
      );
      if (!mounted || request != _request || identity != api.identityVersion) {
        return;
      }
      setState(() {
        final rows = (page['items'] as List).cast<Map<String, dynamic>>();
        _items = more ? [..._items, ...rows] : rows;
        _cursor = page['next_cursor'] as String?;
      });
    } catch (_) {
      if (mounted && request == _request && identity == api.identityVersion) {
        setState(() => _failed = true);
      }
    } finally {
      if (mounted && request == _request) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    Widget filter(
      String label,
      String? value,
      List<DropdownMenuItem<String>> options,
      void Function(String?) changed,
    ) => DropdownButtonFormField<String>(
      key: ValueKey('$label:$value'),
      initialValue: value ?? '',
      isExpanded: true,
      decoration: InputDecoration(labelText: label),
      items: [
        DropdownMenuItem(value: '', child: Text(l10n.activityAll)),
        ...options,
      ],
      onChanged: (value) {
        changed(value == '' ? null : value);
        _load();
      },
    );
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.familyActivity),
        actions: [
          IconButton(
            tooltip: l10n.consumptionReport,
            icon: const Icon(Icons.analytics_outlined),
            onPressed: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => const ConsumptionHistoryScreen(),
              ),
            ),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          await _load();
          await _options();
        },
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(12),
          children: [
            ExpansionTile(
              title: Text(l10n.activityFilters),
              leading: const Icon(Icons.filter_list),
              children: [
                TextField(
                  decoration: InputDecoration(
                    labelText: l10n.activitySearchActor,
                  ),
                  onSubmitted: (value) {
                    setState(() {
                      _actorSearch = value;
                      _actor = null;
                      _product = null;
                    });
                    _options();
                    _load();
                  },
                ),
                TextField(
                  decoration: InputDecoration(
                    labelText: l10n.activitySearchProduct,
                  ),
                  onSubmitted: (value) {
                    setState(() {
                      _productSearch = value;
                      _actor = null;
                      _product = null;
                    });
                    _options();
                    _load();
                  },
                ),
                const SizedBox(height: 12),
                filter(
                  l10n.activityActor,
                  _actor,
                  _actors
                      .map(
                        (a) => DropdownMenuItem(
                          value: a['id'] as String,
                          child: Text(
                            a['name'] as String,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  (value) => _actor = value,
                ),
                const SizedBox(height: 12),
                filter(
                  l10n.activityType,
                  _kind,
                  activityKinds
                      .map(
                        (kind) => DropdownMenuItem(
                          value: kind,
                          child: Text(
                            activityLabel(l10n, kind),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  (value) => _kind = value,
                ),
                const SizedBox(height: 12),
                filter(
                  l10n.activityProduct,
                  _product?.toString(),
                  _products
                      .map(
                        (p) => DropdownMenuItem(
                          value: '${p['id']}',
                          child: Text(
                            p['id']=='unknown' ? l10n.historicalUnknown : '${p['name']}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  (value) => _product = value,
                ),
                if (_optionsFailed)
                  TextButton(
                    onPressed: _options,
                    child: Text(l10n.activityFiltersUnavailable),
                  ),
              ],
            ),
            const SizedBox(height: 16),
            if (_loading) const LinearProgressIndicator(),
            if (_failed)
              Column(
                children: [
                  Text(l10n.activityUnavailable),
                  TextButton(
                    onPressed: () => _load(),
                    child: Text(l10n.authRetry),
                  ),
                ],
              ),
            if (!_loading && !_failed && _items.isEmpty)
              Padding(
                padding: const EdgeInsets.all(24),
                child: Text(l10n.activityEmpty),
              ),
            for (final item in _items) _card(item, l10n),
            if (_cursor != null && !_loading && !_failed)
              OutlinedButton(
                onPressed: () => _load(more: true),
                child: Text(l10n.activityMore),
              ),
          ],
        ),
      ),
    );
  }

  Widget _card(Map<String, dynamic> item, AppLocalizations l10n) {
    final actor = item['actor_name'] as String? ?? l10n.activityUnknownActor;
    final product =
        item['product_name'] as String? ?? l10n.activityUnknownProduct;
    final quantity = item['quantity'] as num?;
    final amount = quantity == null
        ? ''
        : '${NumberFormat.decimalPattern(Localizations.localeOf(context).toLanguageTag()).format(quantity)} ${item['unit'] ?? ''}';
    final timestamp = DateTime.fromMicrosecondsSinceEpoch(
      item['occurred_at'] as int,
      isUtc: true,
    ).toLocal();
    final before = (item['before'] as Map?)?.cast<String, dynamic>() ?? {};
    final after = (item['after'] as Map?)?.cast<String, dynamic>() ?? {};
    final labels = {
      'amount': l10n.activityQuantity,
      'location_name': l10n.activityLocation,
      'best_before_date': l10n.activityExpiry,
      'opened_at': l10n.activityOpened,
      'purchased_date': l10n.activityPurchased,
      'price': l10n.activityPrice,
      'name': l10n.activityProduct,
      'quantity_unit': l10n.activityUnit,
    };
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            CircleAvatar(
              child: Text(
                actor.isEmpty ? '?' : actor.characters.first.toUpperCase(),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(actor, style: Theme.of(context).textTheme.titleSmall),
                  Text(
                    activityLabel(l10n, '${item['kind']}'),
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  Text('$amount${amount.isEmpty ? '' : ' · '}$product'),
                  Text(
                    DateFormat.yMd(
                      Localizations.localeOf(context).toLanguageTag(),
                    ).add_Hm().format(timestamp),
                  ),
                  if (item['batch_id'] != null)
                    Text(l10n.activityBatch('${item['batch_id']}')),
                  for (final key in labels.keys)
                    if (before.containsKey(key) &&
                        after.containsKey(key) &&
                        before[key] != after[key])
                      Text(
                        '${labels[key]}: ${before[key] ?? '–'} → ${after[key] ?? '–'}',
                      ),
                  if (item['source'] == 'legacy') Text(l10n.activityLegacy),
                  if (item['source'] == 'csv') Text(l10n.activityCsv),
                  if (item['source'] == 'bulk') Text(l10n.activityBulk),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
