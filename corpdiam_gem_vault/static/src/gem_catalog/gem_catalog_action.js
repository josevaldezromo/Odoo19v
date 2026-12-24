/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

// Diamonds (Natural & Lab)
const DIAMOND_COLORS = ["D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z"];
const DIAMOND_CLARITIES = ["FL", "IF", "VVS1", "VVS2", "VS1", "VS2", "SI1", "SI2", "I1", "I2"];
const CUT_POLISH_SYMM = ["ID", "EX", "VG", "GD", "F"];
const FLUOR_OPTIONS = ["None", "Faint", "Slight", "Medium", "Strong", "Very Strong"];
const DIAMOND_WEIGHT_RANGES = [
    { label: "0.30-0.39", min: "0.30", max: "0.39" },
    { label: "0.40-0.49", min: "0.40", max: "0.49" },
    { label: "0.50-0.69", min: "0.50", max: "0.69" },
    { label: "0.70-0.89", min: "0.70", max: "0.89" },
    { label: "0.90-0.99", min: "0.90", max: "0.99" },
    { label: "1.00-1.49", min: "1.00", max: "1.49" },
    { label: "1.50-1.99", min: "1.50", max: "1.99" },
    { label: "2.00-2.99", min: "2.00", max: "2.99" },
    { label: "3.00-4.99", min: "3.00", max: "4.99" },
    { label: "5.00+", min: "5.00", max: "" },
];
const PRICE_RANGES_MXN = [
    { label: "$0-20k", min: "0", max: "20000" },
    { label: "$20k-50k", min: "20000", max: "50000" },
    { label: "$50k-100k", min: "50000", max: "100000" },
    { label: "$100k-250k", min: "100000", max: "250000" },
    { label: "$250k-500k", min: "250000", max: "500000" },
    { label: "$500k+", min: "500000", max: "" },
];
const DELIVERY_OPTIONS = [
    { value: "immediate", label: "Inmediata" },
    { value: "usa", label: "1-2 sem" },
    { value: "international", label: "3-4 sem" },
];

// Gems
const GEM_TYPE_OPTIONS = [
    { name: "Esmeralda", dot: "#10b981" },
    { name: "Zafiro", dot: "#2563eb" },
    { name: "Rubí", dot: "#dc2626" },
    { name: "Alejandrita", dot: "#7c3aed" },
    { name: "Tanzanita", dot: "#4f46e5" },
    { name: "Aguamarina", dot: "#38bdf8" },
    { name: "Morganita", dot: "#f472b6" },
    { name: "Espinela", dot: "#e11d48" },
    { name: "Topacio", dot: "#0ea5e9" },
    { name: "Turmalina", dot: "#ec4899" },
    { name: "Granate", dot: "#991b1b" },
    { name: "Peridoto", dot: "#84cc16" },
];
const GEM_COLOR_OPTIONS = [
    { name: "Verde", dot: "#10b981" },
    { name: "Azul", dot: "#2563eb" },
    { name: "Rojo", dot: "#dc2626" },
    { name: "Rosa", dot: "#ec4899" },
    { name: "Amarillo", dot: "#eab308" },
    { name: "Morado", dot: "#9333ea" },
    { name: "Naranja", dot: "#f97316" },
    { name: "Blanco", dot: "#e2e8f0" },
    { name: "Bicolor", dot: "#06b6d4" },
];
const GEM_WEIGHT_RANGES = [
    { label: "0.5-1 ct", min: "0.5", max: "1.0" },
    { label: "1-2 ct", min: "1.0", max: "2.0" },
    { label: "2-3 ct", min: "2.0", max: "3.0" },
    { label: "3-5 ct", min: "3.0", max: "5.0" },
    { label: "5-10 ct", min: "5.0", max: "10.0" },
    { label: "10+ ct", min: "10.0", max: "" },
];
const GEM_ORIGINS = ["Colombia", "Zambia", "Sri Lanka", "Madagascar", "Brazil", "Myanmar", "Thailand", "Mozambique", "Tanzania", "Africa"];
const GEM_CLARITIES = ["Eye Clean", "Very Slightly Included", "Slightly Included", "Moderately Included", "Included"];

// Jewelry
const JEWELRY_GROUP_OPTIONS = ["Anillos", "Aretes", "Collares", "Pulseras", "Dijes", "Churumbelas", "Solitario"];
const JEWELRY_STONE_OPTIONS = ["Diamante", "Esmeralda", "Zafiro", "Rubí", "Aguamarina", "Morganita"];
const GOLD_COLOR_OPTIONS = ["Amarillo", "Blanco", "Rosa", "Combinado", "Platino"];
const GOLD_KARAT_OPTIONS = ["10k", "14k", "18k", "PT950"];

// Melee
const MELEE_SHAPES = ["Round", "Oval", "Radiant", "Emerald", "Pear", "Marquise", "Princess", "Cushion", "Heart", "Baguette", "Asscher"];
const MELEE_WHITE_COLORS = ["D-E-F", "E-F", "G-H", "I-J", "K-L"];
const MELEE_FANCY_COLORS = ["Yellow", "Pink", "Blue", "Brown", "Black", "Green"];
const MELEE_CLARITIES = ["VVS", "VS", "VS1", "VS2", "SI1", "SI2", "I1"];
const MELEE_MM_PRESETS = ["0.70-0.80", "0.80-0.90", "0.90-1.00", "1.00-1.10", "1.10-1.20", "1.20-1.30", "1.30-1.50", "1.50-1.80", "1.80-2.00", "2.00-2.50", "2.50-3.00"];
const MELEE_WEIGHT_RANGES = [
    { label: "0.001 - 0.005 ct", min: "0.001", max: "0.005" },
    { label: "0.005 - 0.01 ct", min: "0.005", max: "0.01" },
    { label: "0.01 - 0.03 ct", min: "0.01", max: "0.03" },
    { label: "0.03 - 0.05 ct", min: "0.03", max: "0.05" },
    { label: "0.05 - 0.10 ct", min: "0.05", max: "0.10" },
    { label: "0.10 - 0.20 ct", min: "0.10", max: "0.20" },
    { label: "0.20 - 0.50 ct", min: "0.20", max: "0.50" },
];

export class GemCatalogAction extends Component {
    static template = "corpdiam_gem_vault.GemCatalogAction";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        const ctx = (this.props.action && this.props.action.context) || {};
        this.saleOrderId = ctx.active_sale_order_id || false;
        this.saleOrderName = ctx.active_sale_order_name || "";

        // Expose option sets
        this.diamondColors = DIAMOND_COLORS;
        this.diamondClarities = DIAMOND_CLARITIES;
        this.cutPolishSymm = CUT_POLISH_SYMM;
        this.fluorOptions = FLUOR_OPTIONS;
        this.diamondWeightRanges = DIAMOND_WEIGHT_RANGES;
        this.priceRangesMxn = PRICE_RANGES_MXN;
        this.deliveryOptions = DELIVERY_OPTIONS;
        this.gemTypeOptions = GEM_TYPE_OPTIONS;
        this.gemColorOptions = GEM_COLOR_OPTIONS;
        this.gemWeightRanges = GEM_WEIGHT_RANGES;
        this.gemOrigins = GEM_ORIGINS;
        this.gemClarities = GEM_CLARITIES;
        this.jewelryGroupOptions = JEWELRY_GROUP_OPTIONS;
        this.jewelryStoneOptions = JEWELRY_STONE_OPTIONS;
        this.goldColorOptions = GOLD_COLOR_OPTIONS;
        this.goldKaratOptions = GOLD_KARAT_OPTIONS;
        this.meleeShapes = MELEE_SHAPES;
        this.meleeWhiteColors = MELEE_WHITE_COLORS;
        this.meleeFancyColors = MELEE_FANCY_COLORS;
        this.meleeClarities = MELEE_CLARITIES;
        this.meleeMmPresets = MELEE_MM_PRESETS;
        this.meleeWeightRanges = MELEE_WEIGHT_RANGES;

        this.state = useState({
            screen: "gate", // "gate" (5-card landing) | "catalog"
            loading: false,
            submitting: false,
            viewMode: "cards", // cards | table
            showAdvancedFilters: true,
            showCartDrawer: false,
            detailItem: null,
            // Melee modal mode ("carat" | "piece")
            meleeModalMode: "carat",
            meleeModalQty: 1.0,
            meleeColorTab: "white", // "white" | "fancy"
            meleeDimMode: "mm", // "mm" | "carat"
            items: [],
            totalMatching: 0,
            hasMore: false,
            loadingMore: false,
            pageSize: 200,
            stats: { total: 0, available: 0, memo: 0, reserved: 0, sold: 0 },
            shapeCounts: {},
            kindCounts: { diamond_nat: 0, diamond_lab: 0, gem: 0, jewelry: 0, melee: 0, immediate: 0 },
            isManager: false,
            activeCompanyId: false,
            activeCompanyName: "",
            companies: [],
            shapes: [],
            labs: [],
            selected: {},
            partnerQuery: "",
            partnerResults: [],
            selectedPartner: null,
            checkoutCompanyId: false,
            checkoutNote: "",
            quoteExtras: { video: false, medidas: false, certificado: false },
            cartIsBigSale: false,
            manualQuoteModal: null,
            showMyCartsDrawer: false,
            myCartRequests: [],
            loadingMyCarts: false,
            myCartsSearch: "",
            myCartsStateFilter: "all",
            cartPriceEdits: {},
            // Mis Ventas (confirmed consolidated sales) + Voucher modal
            showMySalesModal: false,
            showSupplierFeed: false,
            loadingSupplierFeed: false,
            supplierFeedItems: [],
            supplierFeedSources: [],
            canViewSupplierFeed: false,
            supplierFeedAnonymized: false,
            supplierFeedTotal: 0,
            supplierFeedHasMore: false,
            supplierFeedOffset: 0,
            supplierFeedViewMode: "cards",
            feedMediaModal: null,
            supplierFeedFilters: {
                source_code: "all",
                gem_kind: "all",
                shape: "",
                color: "",
                clarity: "",
                carat_min: "",
                carat_max: "",
                price_min: "",
                price_max: "",
                sort: "carat_desc",
                search: "",
            },
            mySalesOrders: [],
            mySalesSummary: { count: 0, total_amount: 0, total_paid: 0, total_due: 0 },
            mySalesSellers: [],
            loadingMySales: false,
            mySalesFilters: { search: "", status: "all", user_id: "", include_draft: false },
            voucherOrder: null,
            // Payment proof upload modal (Block 2)
            paymentModal: null,
            paymentJournals: [],
            isAdminIva: false,
            cartConfirmPartnerId: null,
            filters: {
                kind: "all",
                state: "available_pool",
                search: "",
                shapes: [],
                labs: [],
                colors: [],
                clarities: [],
                cuts: [],
                polishes: [],
                symmetries: [],
                fluorescences: [],
                fancy_only: false,
                delivery_tiers: [],
                subfamilies: [],
                origins: [],
                treatments: [],
                transparencies: [],
                brilliances: [],
                pair_modes: [],
                jewelry_groups: [],
                gold_colors: [],
                gold_karats: [],
                stone_types: [],
                growth_methods: [],
                metals: [],
                ring_size: "",
                size_mm: "",
                carat_min: "",
                carat_max: "",
                price_min: "",
                price_max: "",
                ratio_min: "",
                ratio_max: "",
                has_image: false,
                has_video: false,
                only_in_stock: false,
                sort_by: "newest",
                price_tier: "oro",
            },
        });

        this._searchTimer = null;
        this._partnerTimer = null;

        onWillStart(async () => {
            await Promise.all([this.loadCatalog(), this.loadMyCartRequests(), this.loadSupplierFeedSummary()]);
        });
    }

    // ---- Category helpers ----
    get activeKind() {
        return this.state.filters.kind || "all";
    }
    get isDiamondKind() {
        return this.activeKind === "diamond_nat" || this.activeKind === "diamond_lab";
    }
    get isGemKind() {
        return this.activeKind === "gem";
    }
    get isJewelryKind() {
        return this.activeKind === "jewelry";
    }
    get isMeleeKind() {
        return this.activeKind === "melee";
    }
    get isMeleeLabSelected() {
        return this.state.filters.stone_types.includes("lab");
    }

    get activeCategoryLabel() {
        const labels = {
            diamond_nat: "Diamantes Naturales",
            diamond_lab: "Diamantes de Laboratorio",
            gem: "Gemas",
            jewelry: "Joyería",
            melee: "Melee",
            all: "Catálogo Completo",
        };
        return labels[this.activeKind] || "Catálogo de Gemas";
    }

    get searchPlaceholder() {
        if (this.isMeleeKind) return "Buscar Melee por Folio (M001), calibre mm o bolsa...";
        if (this.isJewelryKind) return "Buscar Joyería por Folio (J001), anillo/collar, metal o talla...";
        if (this.isGemKind) return "Buscar Gema por Folio (G001), Esmeralda/Zafiro o certificado...";
        return this.state.isManager
            ? "Buscar por Folio (F0001), Certificado (GIA/IGI), SKU o Ubicación..."
            : "Buscar por Folio (F0001), Certificado (GIA/IGI) o SKU...";
    }

    get selectedList() {
        return Object.values(this.state.selected);
    }
    get selectedCount() {
        return this.selectedList.length;
    }
    get selectedTotal() {
        return this.selectedList.reduce(
            (acc, s) => acc + Number(s.qty || 1) * Number(s.price_unit || 0),
            0
        );
    }

    get approvedCartsCount() {
        return (this.state.myCartRequests || []).filter((c) => c.state === "approved").length;
    }

    get activeAdvancedFilterCount() {
        const f = this.state.filters;
        let count = 0;
        count +=
            f.colors.length +
            f.clarities.length +
            f.cuts.length +
            f.polishes.length +
            f.symmetries.length +
            f.fluorescences.length +
            f.labs.length +
            f.delivery_tiers.length +
            f.subfamilies.length +
            f.origins.length +
            f.treatments.length +
            f.transparencies.length +
            f.brilliances.length +
            f.pair_modes.length +
            f.jewelry_groups.length +
            f.gold_colors.length +
            f.gold_karats.length +
            f.stone_types.length +
            f.growth_methods.length;
        if (f.fancy_only) count += 1;
        if (f.ring_size) count += 1;
        if (f.size_mm) count += 1;
        if (f.carat_min !== "" || f.carat_max !== "") count += 1;
        if (f.price_min !== "" || f.price_max !== "") count += 1;
        if (f.ratio_min !== "" || f.ratio_max !== "") count += 1;
        if (f.has_image) count += 1;
        if (f.has_video) count += 1;
        if (f.only_in_stock) count += 1;
        return count;
    }

    // ---- Melee Modal live calculation ----
    get meleeModalTotalCarats() {
        const item = this.state.detailItem;
        if (!item) return 0;
        const q = parseFloat(this.state.meleeModalQty) || 0;
        if (this.state.meleeModalMode === "piece") {
            return q * (item.melee_piece_weight || 0.01);
        }
        return q;
    }

    get meleeModalEstimatedTotal() {
        const item = this.state.detailItem;
        if (!item) return 0;
        const q = parseFloat(this.state.meleeModalQty) || 0;
        if (this.state.meleeModalMode === "piece") {
            const pPrice = item.melee_price_piece > 0
                ? item.melee_price_piece
                : (item.price_display || 0) * (item.melee_piece_weight || 0.01);
            return q * pPrice;
        }
        return q * (item.price_display || 0);
    }

    async loadCatalog(append = false) {
        if (append) {
            this.state.loadingMore = true;
        } else {
            this.state.loading = true;
        }
        try {
            const offset = append ? this.state.items.length : 0;
            const res = await this.orm.call("stock.lot", "get_gem_catalog_data", [
                { ...this.state.filters, offset, limit: this.state.pageSize },
            ]);
            const fetched = res.items || [];
            this.state.items = append ? [...this.state.items, ...fetched] : fetched;
            this.state.totalMatching = Number(res.total_matching ?? this.state.items.length);
            this.state.hasMore = Boolean(res.has_more);
            this.state.stats = res.stats || this.state.stats;
            this.state.shapeCounts = res.shape_counts || {};
            this.state.kindCounts = res.kind_counts || this.state.kindCounts;
            this.state.isManager = Boolean(res.is_manager);
            this.state.activeCompanyId = res.active_company_id || false;
            this.state.activeCompanyName = res.active_company_name || "";
            this.state.companies = res.companies || [];
            if (!this.state.checkoutCompanyId && this.state.activeCompanyId) {
                this.state.checkoutCompanyId = this.state.activeCompanyId;
            }
            this.state.shapes = res.shapes || [];
            this.state.labs = res.labs || [];
        } finally {
            this.state.loading = false;
            this.state.loadingMore = false;
        }
    }

    async loadMore() {
        if (this.state.loadingMore || !this.state.hasMore) return;
        await this.loadCatalog(true);
    }

    // ---- Navigation from 5-card Gate ----
    enterCategory(kind) {
        this._clearCategorySpecificFilters(kind);
        this.state.screen = "catalog";
        this.state.showAdvancedFilters = true;
        this.loadCatalog();
    }

    enterImmediateDelivery() {
        this._clearCategorySpecificFilters("all");
        this.state.filters.delivery_tiers = ["immediate"];
        this.state.filters.state = "available_pool";
        this.state.screen = "catalog";
        this.state.showAdvancedFilters = false;
        this.loadCatalog();
    }

    backToGate() {
        this.state.screen = "gate";
    }

    _clearCategorySpecificFilters(kind) {
        Object.assign(this.state.filters, {
            kind,
            shapes: [],
            labs: [],
            colors: [],
            clarities: [],
            cuts: [],
            polishes: [],
            symmetries: [],
            fluorescences: [],
            fancy_only: false,
            delivery_tiers: [],
            subfamilies: [],
            origins: [],
            treatments: [],
            transparencies: [],
            brilliances: [],
            pair_modes: [],
            jewelry_groups: [],
            gold_colors: [],
            gold_karats: [],
            stone_types: [],
            growth_methods: [],
            metals: [],
            ring_size: "",
            size_mm: "",
            carat_min: "",
            carat_max: "",
            price_min: "",
            price_max: "",
            ratio_min: "",
            ratio_max: "",
            has_image: false,
            has_video: false,
        });
    }

    setKind(kind) {
        if (this.state.filters.kind === kind) return;
        this._clearCategorySpecificFilters(kind);
        this.loadCatalog();
    }

    setPriceTier(tier) {
        if (this.state.filters.price_tier === tier) return;
        this.state.filters.price_tier = tier;
        this.loadCatalog();
    }

    setMeleeStoneType(st) {
        const arr = this.state.filters.stone_types;
        if (arr.length === 1 && arr[0] === st) {
            this.state.filters.stone_types = [];
            this.state.filters.growth_methods = [];
        } else {
            this.state.filters.stone_types = [st];
            if (st !== "lab") {
                this.state.filters.growth_methods = [];
            }
        }
        this.loadCatalog();
    }

    setMeleeColorTab(tab) {
        this.state.meleeColorTab = tab;
        this.state.filters.colors = [];
        this.state.filters.fancy_only = tab === "fancy";
        this.loadCatalog();
    }

    selectWeightRange(range) {
        if (this.state.filters.carat_min === range.min && this.state.filters.carat_max === range.max) {
            this.state.filters.carat_min = "";
            this.state.filters.carat_max = "";
        } else {
            this.state.filters.carat_min = range.min;
            this.state.filters.carat_max = range.max;
        }
        this.loadCatalog();
    }

    isWeightRangeActive(range) {
        return this.state.filters.carat_min === range.min && this.state.filters.carat_max === range.max;
    }

    selectPriceRange(range) {
        if (this.state.filters.price_min === range.min && this.state.filters.price_max === range.max) {
            this.state.filters.price_min = "";
            this.state.filters.price_max = "";
        } else {
            this.state.filters.price_min = range.min;
            this.state.filters.price_max = range.max;
        }
        this.loadCatalog();
    }

    isPriceRangeActive(range) {
        return this.state.filters.price_min === range.min && this.state.filters.price_max === range.max;
    }

    toggleMultiFilter(key, value) {
        const arr = this.state.filters[key];
        const idx = arr.indexOf(value);
        if (idx >= 0) {
            arr.splice(idx, 1);
        } else {
            arr.push(value);
        }
        this.loadCatalog();
    }

    hasMultiFilter(key, value) {
        return this.state.filters[key].includes(value);
    }

    onFilterChange() {
        this.loadCatalog();
    }

    onSearchInput(ev) {
        this.state.filters.search = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadCatalog(), 250);
    }

    resetFilters() {
        const currentKind = this.state.filters.kind;
        this._clearCategorySpecificFilters(currentKind);
        this.state.filters.search = "";
        this.state.filters.state = "available_pool";
        this.state.filters.only_in_stock = false;
        this.state.filters.sort_by = "newest";
        this.loadCatalog();
    }

    // ---- Detail Modal ----
    openDetail(item) {
        this.state.detailItem = item;
        this.state.meleeModalMode = "carat";
        this.state.meleeModalQty = item.is_melee ? Math.min(1.0, item.qty_available || 1.0) : 1.0;
    }

    closeDetail() {
        this.state.detailItem = null;
    }

    addMeleeFromModal() {
        const item = this.state.detailItem;
        if (!item) return;
        const ctQty = Math.max(0.01, Number(this.meleeModalTotalCarats.toFixed(3)));
        this.state.selected[item.id] = {
            lot_id: item.id,
            name: item.name,
            cert_number: item.cert_number || "",
            shape: item.shape || item.subfamily || item.kind_label,
            carat: item.carat || 0,
            color: item.color || "",
            clarity: item.clarity || "",
            qty: ctQty,
            price_unit: item.price_display || item.price_oro || 0.0,
            is_melee: true,
            max_qty: item.qty_available || 0,
            uom_name: item.uom_name || "ct",
            image_url: item.image_url || "",
        };
        this.notification.add(_t("Agregado al carrito: %s (%s ct).", item.name, ctQty), {
            type: "success",
        });
        this.closeDetail();
    }

    buildClientShareText(item) {
        const lines = [];
        const titleParts = [item.shape || item.subfamily || item.kind_label];
        if (item.carat) titleParts.push(`${Number(item.carat).toFixed(2)} ct`);
        lines.push(`💎 *${titleParts.filter(Boolean).join(" · ")}* (${item.name})`);
        const specs = [];
        if (item.color) specs.push(`Color: ${item.color}`);
        if (item.clarity) specs.push(`Claridad: ${item.clarity}`);
        if (item.cut) specs.push(`Corte: ${item.cut}`);
        if (item.polish) specs.push(`Pulido: ${item.polish}`);
        if (item.symmetry) specs.push(`Simetría: ${item.symmetry}`);
        if (item.fluorescence) specs.push(`Fluor: ${item.fluorescence}`);
        if (item.origin) specs.push(`Origen: ${item.origin}`);
        if (specs.length) lines.push(specs.join(" | "));
        if (item.measurements) {
            let m = `Medidas: ${item.measurements}`;
            if (item.ratio) m += ` (Ratio ${Number(item.ratio).toFixed(2)})`;
            lines.push(m);
        }
        if (item.cert_number) {
            const labPrefix = item.lab && item.lab !== "NONE" ? `${item.lab} ` : "";
            lines.push(`Certificado: ${labPrefix}${item.cert_number}`);
        }
        if (item.price_display > 0) {
            lines.push(`Precio: *${this.fmtMoney(item.price_display)} MXN*`);
        } else {
            lines.push(`Precio: *Por cotizar*`);
        }
        if (item.cert_verify_url) {
            lines.push(`Ver certificado: ${item.cert_verify_url}`);
        }
        if (item.video_url) {
            lines.push(`Video 360°: ${item.video_url}`);
        }
        return lines.join("\n");
    }

    async copyShareText(item) {
        const text = this.buildClientShareText(item);
        try {
            await navigator.clipboard.writeText(text);
            this.notification.add(_t("Ficha copiada lista para WhatsApp (sin costos internos)."), {
                type: "success",
            });
        } catch {
            this.notification.add(_t("No se pudo copiar al portapapeles; usa el botón de WhatsApp."), {
                type: "warning",
            });
        }
    }

    openWhatsAppShare(item) {
        const text = encodeURIComponent(this.buildClientShareText(item));
        window.open(`https://wa.me/?text=${text}`, "_blank", "noopener,noreferrer");
    }

    // ---- Cart / Paquete Drawer ----
    openCartDrawer() {
        this.state.showCartDrawer = true;
        if (!this.saleOrderId && this.state.partnerResults.length === 0) {
            this.searchPartners("");
        }
    }

    closeCartDrawer() {
        this.state.showCartDrawer = false;
    }

    toggleSelect(item) {
        if (item.state === "sold" || (item.state === "reserved" && !item.is_melee)) {
            this.notification.add(_t("Esta pieza no está disponible (%s).", item.state_label), {
                type: "warning",
            });
            return;
        }
        if (this.state.selected[item.id]) {
            delete this.state.selected[item.id];
        } else {
            this.state.selected[item.id] = {
                lot_id: item.id,
                name: item.name,
                cert_number: item.cert_number || "",
                shape: item.shape || item.subfamily || item.kind_label,
                carat: item.carat || 0,
                color: item.color || "",
                clarity: item.clarity || "",
                qty: item.is_melee ? Math.min(1.0, item.qty_available || 1.0) : 1.0,
                price_unit: item.price_display || item.price_oro || 0.0,
                is_melee: item.is_melee,
                max_qty: item.qty_available || 0,
                uom_name: item.uom_name || "",
                image_url: item.image_url || "",
            };
        }
    }

    removeFromCart(lotId) {
        delete this.state.selected[lotId];
    }

    clearCart() {
        this.state.selected = {};
    }

    isSelected(lotId) {
        return Boolean(this.state.selected[lotId]);
    }

    onMeleeQtyChange(lotId, ev) {
        const entry = this.state.selected[lotId];
        if (entry) {
            entry.qty = parseFloat(ev.target.value) || 0;
        }
    }

    onCartPriceChange(lotId, ev) {
        const entry = this.state.selected[lotId];
        if (entry) {
            entry.price_unit = parseFloat(ev.target.value) || 0;
        }
    }

    onPartnerQueryInput(ev) {
        this.state.partnerQuery = ev.target.value;
        this.state.selectedPartner = null;
        clearTimeout(this._partnerTimer);
        this._partnerTimer = setTimeout(() => this.searchPartners(this.state.partnerQuery), 220);
    }

    async searchPartners(query) {
        const res = await this.orm.call("stock.lot", "search_gem_catalog_partners", [query || ""]);
        this.state.partnerResults = res || [];
    }

    selectPartner(partner) {
        this.state.selectedPartner = partner;
        this.state.partnerQuery = partner.name;
        this.state.partnerResults = [];
    }

    clearSelectedPartner() {
        this.state.selectedPartner = null;
        this.state.partnerQuery = "";
        this.searchPartners("");
    }

    async confirmAddToSaleOrder() {
        if (!this.saleOrderId || this.selectedCount === 0 || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const entries = this.selectedList.map((s) => ({
                lot_id: s.lot_id,
                qty: s.qty,
                price_unit: s.price_unit,
            }));
            const res = await this.orm.call(
                "sale.order",
                "action_add_gem_lots_from_catalog",
                [[this.saleOrderId], entries]
            );
            this.notification.add(
                _t("Se agregaron %s pieza(s) a %s.", res.added, res.order_name),
                { type: "success" }
            );
            this.state.showCartDrawer = false;
            this.action.doAction({
                type: "ir.actions.act_window",
                res_model: "sale.order",
                res_id: this.saleOrderId,
                views: [[false, "form"]],
                target: "current",
            });
        } finally {
            this.state.submitting = false;
        }
    }

    async createQuotationFromCart() {
        if (this.selectedCount === 0 || this.state.submitting) return;
        if (!this.state.selectedPartner) {
            this.notification.add(_t("Selecciona un cliente antes de crear la cotización."), {
                type: "warning",
            });
            return;
        }
        this.state.submitting = true;
        try {
            const entries = this.selectedList.map((s) => ({
                lot_id: s.lot_id,
                qty: s.qty,
                price_unit: s.price_unit,
            }));
            const res = await this.orm.call(
                "sale.order",
                "action_create_quotation_from_gem_catalog",
                [
                    this.state.selectedPartner.id,
                    entries,
                    this.state.checkoutCompanyId || false,
                    this.state.checkoutNote || "",
                    true,
                ]
            );
            this.notification.add(
                _t("Venta %s confirmada automáticamente con %s pieza(s). Ya puedes cargar el comprobante de pago aquí.", res.order_name, res.added),
                { type: "success" }
            );
            this.state.selected = {};
            this.state.showCartDrawer = false;
            this.state.mySalesFilters.status = "all";
            this.state.mySalesFilters.search = "";
            await Promise.all([this.loadCatalog(), this.loadMySales()]);
            this.state.showMySalesModal = true;
            const created = (this.state.mySalesOrders || []).find((o) => o.id === res.order_id);
            if (created) {
                await this.openPaymentModal(created);
            }
        } finally {
            this.state.submitting = false;
        }
    }

    async sendCartToPurchases(requestType) {
        if (!this.state.selectedPartner) {
            this.notification.add(_t("Selecciona un cliente antes de solicitar un Hold o Cotización."), { type: "warning" });
            return;
        }
        if (this.selectedCount === 0 || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const entries = this.selectedList.map((s) => ({
                lot_id: s.lot_id,
                qty: s.qty,
                price_unit: s.price_unit,
            }));
            const res = await this.orm.call(
                "corpdiam.gem.cart.request",
                "create_cart_request",
                [
                    requestType,
                    entries,
                    this.state.selectedPartner ? this.state.selectedPartner.id : false,
                    this.state.checkoutCompanyId || false,
                    this.state.checkoutNote || "",
                    Boolean(this.state.cartIsBigSale || this.selectedTotal >= 100000),
                    "catalog",
                    this.selectedQuoteExtrasText,
                ]
            );
            this.notification.add(
                _t("Solicitud %s enviada a Compras (%s pieza/s).", res.name, res.line_count),
                { type: "success" }
            );
            this.state.selected = {};
            this.state.checkoutNote = "";
            this.state.cartIsBigSale = false;
            this.state.quoteExtras = { video: false, medidas: false, certificado: false };
            this.state.showCartDrawer = false;
            await this.loadMyCartRequests();
            this.loadSupplierFeedSummary();
            this.state.showMyCartsDrawer = true;
        } finally {
            this.state.submitting = false;
        }
    }

    get hasSupplierItemsInCart() {
        const items = Object.values(this.state.selected || {});
        if (!items.length) return false;
        return items.some((it) => {
            const name = String(it.name || "").toUpperCase();
            return (
                it.delivery_tier !== "immediate" ||
                name.startsWith("F-ALTR-") ||
                name.startsWith("API-") ||
                name.startsWith("SUP-") ||
                Boolean(it.is_supplier_feed)
            );
        });
    }

    get selectedQuoteExtrasText() {
        const ex = this.state.quoteExtras || {};
        const arr = [];
        if (ex.video) arr.push("Video");
        if (ex.medidas) arr.push("Medidas");
        if (ex.certificado) arr.push("Certificado / Certificadora");
        return arr.join(" · ");
    }

    async requestQuoteWithConfirm() {
        const extras = this.selectedQuoteExtrasText || "Ninguno";
        const isBig = Boolean(this.state.cartIsBigSale || this.selectedTotal >= 100000);
        const ok = window.confirm(
            `⚠️ VERIFICACIÓN ANTES DE ENVIAR A COMPRAS:\n\n` +
            `• Piezas: ${this.selectedCount}\n` +
            `• Extras solicitados: ${extras}\n` +
            `• Venta Grande: ${isBig ? "SÍ (💎 Prioridad)" : "No"}\n\n` +
            `¿Confirmas que todos los datos están correctamente verificados?`
        );
        if (!ok) return;
        await this.sendCartToPurchases("quote");
    }

    get manualShapeOptions() {
        return [
            "Round", "Oval", "Pear", "Cush Mod", "Cush Brill", "Emerald", "Radiant",
            "Princess", "Asscher", "Square", "Marquise", "Heart", "Trilliant", "Euro Cut",
            "Old Miner", "Briolette", "Rose Cut", "Lozenge", "Baguette", "Tap Bag",
            "Half Moon", "Flanders", "Trapezoid", "Bullets", "Kite", "Shield", "Star",
            "Pentagonal", "Hexagonal", "Octagonal", "Portuguese", "Moval Cut", "Lily",
            "Oval Step", "Pear Step", "Calf Head", "Capsule", "Dutch Marquise",
            "Criss Cut", "Cadillac", "Other",
        ];
    }

    get manualGemTypeOptions() {
        return [
            "Diamante", "Rubí", "Zafiro", "Esmeralda", "Aguamarina", "Citrino", "Spinel",
            "Peridoto", "Turmalina", "Amatista", "Zirconia", "Alejandrita", "Topacio (Topaz)",
            "Turquesa", "Tanzanita", "Granate (Garnet)", "Morganita", "Calcedonia",
            "Lapislázuli", "Cornalina", "Jade", "Ópalo (Opal)", "Otra",
        ];
    }

    get isManualPhotoRequired() {
        const d = this.state.manualQuoteModal && this.state.manualQuoteModal.draft;
        if (!d) return false;
        if (d.category === "jewelry" || d.category === "gem") return true;
        if (d.category === "diamond_lab" || d.category === "diamond_nat") {
            return String(d.color || "").toLowerCase().includes("fancy");
        }
        return false;
    }

    _emptyManualDraft() {
        return {
            category: "diamond_lab",
            gem_type: "",
            stone_nature: "",
            melee_kind: "Diamantes",
            shape: "",
            carat: "",
            color: "",
            clarity: "",
            lab: "",
            ratio: "",
            measurements: "",
            jewelry_type: "",
            metal: "",
            size: "",
            origin: "",
            budget_usd: "",
            item_note: "",
            photo_b64: "",
            photo_name: "",
        };
    }

    openManualQuoteModal() {
        this.state.manualQuoteModal = {
            draft: this._emptyManualDraft(),
            items: [],
            note: "",
            is_big_sale: false,
        };
    }

    closeManualQuoteModal() {
        this.state.manualQuoteModal = null;
    }

    onManualQuotePhotoChange(ev) {
        const file = ev.target.files && ev.target.files[0];
        if (!file || !this.state.manualQuoteModal) return;
        const fname = file.name;
        const reader = new FileReader();
        reader.onload = () => {
            if (this.state.manualQuoteModal && this.state.manualQuoteModal.draft) {
                this.state.manualQuoteModal.draft.photo_b64 = reader.result || "";
                this.state.manualQuoteModal.draft.photo_name = fname;
            }
        };
        reader.readAsDataURL(file);
    }

    addManualQuotePiece() {
        const m = this.state.manualQuoteModal;
        if (!m) return;
        const d = m.draft;
        if (d.category === "jewelry") {
            if (!d.jewelry_type || !d.metal || !(d.size || "").trim()) {
                this.notification.add(_t("Completa Tipo de Pieza, Metal y Talla/Largo."), { type: "warning" });
                return;
            }
        } else if (d.category === "melee") {
            if (!d.melee_kind || !d.stone_nature || !d.shape || !(d.measurements || "").trim() || !(d.carat || "").trim()) {
                this.notification.add(_t("Completa Tipo de Melee, Laboratorio/Natural, Forma, Medida y Cantidad/Peso."), { type: "warning" });
                return;
            }
        } else if (d.category === "gem") {
            if (!d.gem_type || !d.stone_nature || !d.shape || !(d.carat || "").trim()) {
                this.notification.add(_t("Completa Tipo de Gema, Laboratorio/Natural, Forma y Quilataje."), { type: "warning" });
                return;
            }
        } else {
            if (!d.shape || !(d.carat || "").trim() || !d.color || !d.clarity) {
                this.notification.add(_t("Completa Forma, Quilataje, Color y Claridad."), { type: "warning" });
                return;
            }
        }
        if (this.isManualPhotoRequired && !d.photo_b64) {
            this.notification.add(_t("La fotografía de referencia es obligatoria para esta selección."), { type: "warning" });
            return;
        }
        const catNames = { diamond_lab: "Diamante Lab", diamond_nat: "Diamante Nat", gem: "Gema", jewelry: "Joyería", melee: "Melee" };
        const parts = d.category === "jewelry"
            ? [catNames[d.category], d.jewelry_type, d.metal, d.size, d.gem_type, d.stone_nature, d.shape, d.carat ? `${d.carat}ct` : "", d.color]
            : d.category === "melee"
            ? [catNames[d.category], d.melee_kind, d.melee_kind === "Gemas" ? d.gem_type : "", d.stone_nature, d.shape, d.measurements, d.carat, d.color, d.clarity]
            : d.category === "gem"
            ? [catNames[d.category], d.gem_type, d.stone_nature, d.shape, `${d.carat}ct`, d.color, d.clarity, d.lab, d.ratio ? `Ratio ${d.ratio}` : "", d.measurements]
            : [catNames[d.category], d.shape, `${d.carat}ct`, d.color, d.clarity, d.lab, d.ratio ? `Ratio ${d.ratio}` : "", d.measurements];
        if (d.origin) parts.push(`Origen: ${d.origin}`);
        const budget = Number(d.budget_usd || 0);
        m.items.push({
            ...d,
            budget_usd: budget,
            preview_label: parts.filter(Boolean).join(" · "),
        });
        const totalBudget = m.items.reduce((acc, x) => acc + Number(x.budget_usd || 0), 0);
        if (totalBudget >= 5000) {
            m.is_big_sale = true;
        }
        m.draft = this._emptyManualDraft();
        this.notification.add(_t("Pieza agregada (%s en lista). Puedes agregar otra o enviar a Compras.", m.items.length), { type: "success" });
    }

    removeManualQuotePiece(idx) {
        if (!this.state.manualQuoteModal) return;
        this.state.manualQuoteModal.items.splice(idx, 1);
    }

    async submitManualQuoteWithConfirm() {
        const m = this.state.manualQuoteModal;
        if (!m || this.state.submitting) return;
        if (!m.items.length) {
            this.notification.add(_t("Primero da clic en 'Agregar pieza a lista' para agregar al menos 1 producto."), { type: "warning" });
            return;
        }
        const totalBudget = m.items.reduce((acc, x) => acc + Number(x.budget_usd || 0), 0);
        const isBig = Boolean(m.is_big_sale || totalBudget >= 5000);
        const linesPreview = m.items.map((x, i) => `${i + 1}. ${x.preview_label}`).join("\n");
        const ok = window.confirm(
            `⚠️ CANDADO DE VERIFICACIÓN — COTIZACIÓN MANUAL (${m.items.length} pieza/s):\n\n${linesPreview}\n\n` +
            `• Presupuesto total: ${totalBudget > 0 ? "$" + totalBudget.toLocaleString("en-US") + " USD" : "Sin especificar"}\n` +
            `• Venta Grande: ${isBig ? "SÍ (💎 Prioridad)" : "No"}\n\n` +
            `Verifica que todos los campos estén correctos antes de enviar a Compras. ¿Enviar ahora?`
        );
        if (!ok) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.cart.request", "create_manual_quote_request", [{
                items: m.items,
                note: m.note || "",
                is_big_sale: isBig,
                partner_id: this.state.selectedPartner ? this.state.selectedPartner.id : false,
                company_id: this.state.checkoutCompanyId || false,
            }]);
            this.notification.add(_t("Cotización Manual %s enviada a Compras (%s pieza/s).", res.name, m.items.length), { type: "success" });
            this.state.manualQuoteModal = null;
            this.state.showCartDrawer = false;
            await this.loadMyCartRequests();
            this.state.showMyCartsDrawer = true;
        } finally {
            this.state.submitting = false;
        }
    }

    async setMyCartsStateFilter(st) {
        this.state.myCartsStateFilter = st;
        await this.loadMyCartRequests();
    }

    async loadMyCartRequests() {
        this.state.loadingMyCarts = true;
        try {
            const sf = this.state.myCartsStateFilter || "all";
            const res = await this.orm.call(
                "corpdiam.gem.cart.request",
                "get_my_cart_requests",
                [60, false, this.state.myCartsSearch || "", sf === "all" ? "" : sf]
            );
            this.state.myCartRequests = res || [];
            const edits = {};
            for (const c of this.state.myCartRequests) {
                for (const ln of c.lines || []) {
                    edits[ln.id] = ln.new_price_mxn > 0 ? ln.new_price_mxn : (ln.old_price_mxn || 0);
                }
            }
            this.state.cartPriceEdits = edits;
        } finally {
            this.state.loadingMyCarts = false;
        }
    }

    onCartPriceInput(lineId, ev) {
        const val = parseFloat(ev.target.value);
        this.state.cartPriceEdits[lineId] = Number.isFinite(val) ? val : 0;
    }

    async saveCartPrices(cart) {
        if (this.state.submitting) return;
        const updates = (cart.lines || [])
            .filter((ln) => ln.supplier_available)
            .map((ln) => ({
                id: ln.id,
                new_price_mxn: Number(this.state.cartPriceEdits[ln.id] ?? ln.effective_price_mxn ?? 0),
            }));
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.cart.request", "action_update_seller_prices", [[cart.id], updates]);
            this.notification.add(_t("Precios actualizados en %s.", cart.name), { type: "success" });
            await this.loadMyCartRequests();
        } finally {
            this.state.submitting = false;
        }
    }

    async removeCartLine(cart, ln) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.cart.request", "action_remove_cart_line", [[cart.id], ln.id]);
            this.notification.add(_t("Pieza %s eliminada de %s.", ln.lot_name, cart.name), { type: "info" });
            await this.loadMyCartRequests();
            await this.loadCatalog();
        } finally {
            this.state.submitting = false;
        }
    }

    async loadMySales() {
        this.state.loadingMySales = true;
        try {
            const f = this.state.mySalesFilters;
            const res = await this.orm.call("sale.order", "action_get_my_gem_sales", [{
                search: f.search || "",
                status: f.status || "all",
                user_id: f.user_id || "",
                include_draft: !!f.include_draft,
            }]);
            this.state.mySalesOrders = res.orders || [];
            this.state.mySalesSummary = res.summary || { count: 0, total_amount: 0, total_paid: 0, total_due: 0 };
            this.state.mySalesSellers = res.sellers || [];
        } finally {
            this.state.loadingMySales = false;
        }
    }

    async openMySalesModal() {
        this.state.showMySalesModal = true;
        await this.loadMySales();
    }

    closeMySalesModal() {
        this.state.showMySalesModal = false;
    }

    openVoucherModal(order) {
        this.state.voucherOrder = order;
    }

    closeVoucherModal() {
        this.state.voucherOrder = null;
    }

    printVoucher() {
        window.print();
    }

    async setMySalesStatus(st) {
        this.state.mySalesFilters.status = st;
        await this.loadMySales();
    }

    orderPaidPct(ord) {
        if (!ord || !ord.amount_total || ord.amount_total <= 0) return 0;
        return Math.min(100, Math.round(((ord.amount_paid || 0) / ord.amount_total) * 100));
    }

    summaryPaidPct() {
        const s = this.state.mySalesSummary || {};
        if (!s.total_amount || s.total_amount <= 0) return 0;
        return Math.min(100, Math.round(((s.total_paid || 0) / s.total_amount) * 100));
    }

    payStatusBadge(st) {
        if (st === "paid") return "text-bg-success";
        if (st === "pending_validation") return "text-bg-info";
        if (st === "partial") return "text-bg-warning";
        return "text-bg-danger";
    }

    async openPaymentModal(ord) {
        const res = await this.orm.call("sale.order", "action_get_catalog_payment_journals", []);
        const journals = res.journals || [];
        this.state.paymentJournals = journals;
        this.state.isAdminIva = Boolean(res.is_admin_iva);
        const firstJ = journals[0] || null;
        const pdvFinal = Number(ord.pdv_final || ord.amount_total || 0);
        this.state.paymentModal = {
            order_id: ord.id,
            order_name: ord.name,
            partner_name: ord.partner_name,
            pdv_final: pdvFinal,
            iva_discount: 0,
            amount_untaxed: Number(ord.amount_untaxed || ord.amount_total || 0),
            amount_paid: Number(ord.amount_paid || 0),
            has_posted_inv: Boolean(ord.has_posted_inv),
            amount_total: ord.amount_total,
            amount_due: ord.amount_due,
            journal_id: firstJ ? String(firstJ.id) : "",
            amount: ord.amount_due > 0 ? ord.amount_due : ord.amount_total,
            reference: "",
            file_name: "",
            file_b64: "",
            force_iva_mode: "auto", // "auto" | "yes" | "no" (admin only)
        };
        this._recomputePaymentModalTotals();
    }

    _recomputePaymentModalTotals() {
        const m = this.state.paymentModal;
        if (!m || m.has_posted_inv || !m.pdv_final) return;
        const j = (this.state.paymentJournals || []).find((x) => String(x.id) === String(m.journal_id)) || null;
        let appliesIva = Boolean(j && j.auto_iva);
        if (m.force_iva_mode === "yes") appliesIva = true;
        else if (m.force_iva_mode === "no") appliesIva = false;
        const effTotal = appliesIva
            ? Math.round(m.pdv_final * 100) / 100
            : Math.round((m.pdv_final / 1.16) * 100) / 100;
        m.iva_discount = appliesIva ? 0 : Math.max(0, Math.round((m.pdv_final - effTotal) * 100) / 100);
        const effDue = Math.max(0, Math.round((effTotal - (m.amount_paid || 0)) * 100) / 100);
        m.amount_total = effTotal;
        m.amount_due = effDue;
        m.amount = effDue > 0 ? effDue : effTotal;
    }

    onPaymentJournalChange(ev) {
        if (!this.state.paymentModal) return;
        this.state.paymentModal.journal_id = ev.target.value;
        this._recomputePaymentModalTotals();
    }

    onPaymentIvaModeChange(ev) {
        if (!this.state.paymentModal) return;
        this.state.paymentModal.force_iva_mode = ev.target.value;
        this._recomputePaymentModalTotals();
    }

    closePaymentModal() {
        this.state.paymentModal = null;
    }

    get selectedPaymentJournal() {
        const pm = this.state.paymentModal;
        if (!pm || !pm.journal_id) return null;
        return (this.state.paymentJournals || []).find((j) => String(j.id) === String(pm.journal_id)) || null;
    }

    onPaymentFileChange(ev) {
        const file = ev.target.files && ev.target.files[0];
        if (!file || !this.state.paymentModal) return;
        this.state.paymentModal.file_name = file.name;
        const reader = new FileReader();
        reader.onload = () => {
            if (this.state.paymentModal) {
                this.state.paymentModal.file_b64 = reader.result || "";
            }
        };
        reader.readAsDataURL(file);
    }

    async submitPaymentProof() {
        const pm = this.state.paymentModal;
        if (!pm || this.state.submitting) return;
        if (!pm.journal_id) {
            this.notification.add(_t("Selecciona la cuenta bancaria."), { type: "warning" });
            return;
        }
        if (!(Number(pm.amount) > 0)) {
            this.notification.add(_t("Ingresa un monto válido mayor a $0."), { type: "warning" });
            return;
        }
        let forceIva = null;
        if (this.state.isAdminIva && pm.force_iva_mode === "yes") forceIva = true;
        if (this.state.isAdminIva && pm.force_iva_mode === "no") forceIva = false;

        this.state.submitting = true;
        try {
            const res = await this.orm.call(
                "sale.order",
                "action_submit_payment_proof_from_catalog",
                [
                    pm.order_id,
                    Number(pm.journal_id),
                    Number(pm.amount),
                    pm.reference || "",
                    pm.file_name || "",
                    pm.file_b64 || "",
                    forceIva,
                ]
            );
            this.notification.add(
                _t("Comprobante cargado para %s. Factura en borrador creada y enviada a validación de Finanzas (Finanzas).", res.order_name),
                { type: "success" }
            );
            this.state.paymentModal = null;
            await this.loadMySales();
        } finally {
            this.state.submitting = false;
        }
    }

    async openMyCartsDrawer() {
        this.state.showMyCartsDrawer = true;
        if (!this.state.selectedPartner && this.state.partnerResults.length === 0) {
            this.searchPartners("");
        }
        await this.loadMyCartRequests();
    }

    closeMyCartsDrawer() {
        this.state.showMyCartsDrawer = false;
    }

    async releaseCartRequest(cart) {
        const msg = `¿Liberar ${cart.name} (${cart.partner_name || "sin cliente"})? Las piezas volverán a estar disponibles en el catálogo para todas las vendedoras.`;
        if (!window.confirm(msg)) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.cart.request", "action_release_cart", [[cart.id], "Liberado por vendedora desde Catálogo"]);
            this.notification.add(_t("Hold %s liberado. Las piezas ya están disponibles nuevamente.", cart.name), { type: "info" });
            await Promise.all([this.loadMyCartRequests(), this.loadCatalog()]);
        } finally {
            this.state.submitting = false;
        }
    }

    async confirmSaleFromCart(cart) {
        if (this.state.submitting) return;
        const pid = cart.partner_id || (this.state.selectedPartner ? this.state.selectedPartner.id : false);
        if (!pid) {
            this.notification.add(_t("Selecciona un cliente arriba antes de confirmar la venta de %s.", cart.name), {
                type: "warning",
            });
            return;
        }
        this.state.submitting = true;
        try {
            const updates = (cart.lines || [])
                .filter((ln) => ln.supplier_available)
                .map((ln) => ({
                    id: ln.id,
                    new_price_mxn: Number(this.state.cartPriceEdits[ln.id] ?? ln.effective_price_mxn ?? 0),
                }));
            if (updates.length > 0) {
                await this.orm.call("corpdiam.gem.cart.request", "action_update_seller_prices", [[cart.id], updates]);
            }
            const res = await this.orm.call(
                "corpdiam.gem.cart.request",
                "action_confirm_sale_from_cart",
                [[cart.id], pid, true]
            );
            this.notification.add(
                _t("Orden de Venta %s confirmada automáticamente desde %s.", res.order_name, cart.name),
                { type: "success" }
            );
            this.state.showMyCartsDrawer = false;
            this.state.mySalesFilters.status = "all";
            this.state.mySalesFilters.search = "";
            await Promise.all([this.loadCatalog(), this.loadMyCartRequests(), this.loadMySales()]);
            this.state.showMySalesModal = true;
            const created = (this.state.mySalesOrders || []).find((o) => o.id === res.order_id);
            if (created) {
                await this.openPaymentModal(created);
            }
        } finally {
            this.state.submitting = false;
        }
    }

    openSaleOrderForm(orderId) {
        if (!orderId) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sale.order",
            res_id: orderId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    cartStateBadge(st) {
        if (st === "approved") return "text-bg-success";
        if (st === "requested_supplier") return "text-bg-info";
        if (st === "converted") return "text-bg-primary";
        if (st === "rejected" || st === "cancelled") return "text-bg-danger";
        return "text-bg-warning";
    }

    async loadSupplierFeedSummary() {
        try {
            const res = await this.orm.call("corpdiam.supplier.feed.item", "action_search_feed_items", [{ limit: 1 }]);
            const allowed = Boolean(res && res.allowed !== false);
            this.state.canViewSupplierFeed = allowed;
            this.state.supplierFeedAnonymized = Boolean(res && res.is_anonymized);
            this.state.supplierFeedTotal = allowed ? ((res && res.total) || 0) : 0;
            this.state.supplierFeedSources = allowed ? ((res && res.sources) || []) : [];
            if (!allowed && this.state.screen === "supplier_feed") {
                this.state.screen = "home";
            }
        } catch {
            this.state.canViewSupplierFeed = false;
        }
    }

    async enterSupplierFeedCategory() {
        if (!this.state.canViewSupplierFeed) return;
        this.state.screen = "supplier_feed";
        this.state.showSupplierFeed = false;
        await this.loadSupplierFeed(false);
    }

    async openSupplierFeedModal() {
        await this.enterSupplierFeedCategory();
    }

    closeSupplierFeedModal() {
        this.state.showSupplierFeed = false;
        this.state.screen = "home";
    }

    async setSupplierFeedSource(code) {
        this.state.supplierFeedFilters.source_code = code;
        await this.loadSupplierFeed(false);
    }

    async setSupplierFeedKind(kind) {
        this.state.supplierFeedFilters.gem_kind = kind;
        await this.loadSupplierFeed(false);
    }

    async setSupplierFeedShape(shape) {
        this.state.supplierFeedFilters.shape = this.state.supplierFeedFilters.shape === shape ? "" : shape;
        await this.loadSupplierFeed(false);
    }

    feedProviderBadge(code) {
        const map = {
            pldlive: "text-bg-primary",
            greenstar: "text-bg-success",
            sheetal: "text-bg-dark",
            gemorder: "text-bg-danger",
            vdblab: "text-bg-info",
            vdbnat: "text-bg-warning",
        };
        return map[code] || "text-bg-secondary";
    }

    async resetSupplierFeedFilters() {
        this.state.supplierFeedFilters = {
            source_code: "all",
            gem_kind: "all",
            shape: "",
            color: "",
            clarity: "",
            carat_min: "",
            carat_max: "",
            price_min: "",
            price_max: "",
            sort: "carat_desc",
            search: "",
        };
        await this.loadSupplierFeed(false);
    }

    openFeedMediaModal(fitem, tab = "photo") {
        let activeTab = tab;
        if (activeTab === "photo" && !fitem.photo_url) {
            activeTab = fitem.video_url ? "video" : (fitem.cert_url ? "cert" : "photo");
        }
        if (activeTab === "video" && !fitem.video_url) {
            activeTab = fitem.photo_url ? "photo" : "cert";
        }
        if (activeTab === "cert" && !fitem.cert_url) {
            activeTab = fitem.photo_url ? "photo" : "video";
        }
        this.state.feedMediaModal = {
            isCatalogLot: false,
            rawLot: null,
            item: fitem,
            tab: activeTab,
            mediaLoading: activeTab === "video" || (activeTab === "cert" && !this.isIframeBlockedCertUrl(fitem.cert_url)),
        };
    }

    openCatalogItemMediaModal(lotItem, tab = "photo") {
        const photoUrl = lotItem.image_url || "";
        const videoUrl = lotItem.video_url || "";
        const certUrl = lotItem.cert_url || "";
        if (!photoUrl && !videoUrl && !certUrl) {
            this.openDetail(lotItem);
            return;
        }
        let activeTab = tab;
        if (activeTab === "photo" && !photoUrl) {
            activeTab = videoUrl ? "video" : "cert";
        }
        if (activeTab === "video" && !videoUrl) {
            activeTab = photoUrl ? "photo" : "cert";
        }
        this.state.feedMediaModal = {
            isCatalogLot: true,
            rawLot: lotItem,
            item: {
                id: lotItem.id,
                source_code: "stock",
                supplier_name: lotItem.name,
                supplier_sku: lotItem.cert_number || lotItem.kind_label || "",
                shape: lotItem.shape || lotItem.subfamily || lotItem.kind_label || "Pieza",
                carat: lotItem.carat || 0,
                color: lotItem.color || "",
                clarity: lotItem.clarity || "",
                lab: lotItem.lab || "",
                cert_number: lotItem.cert_number || "",
                measurements: lotItem.measurements || "",
                price_usd: 0,
                price_mxn_display: lotItem.price_display || 0,
                photo_url: photoUrl,
                video_url: videoUrl,
                cert_url: certUrl,
            },
            tab: activeTab,
            mediaLoading: activeTab === "video" || activeTab === "cert",
        };
    }

    setLightboxTab(newTab) {
        if (!this.state.feedMediaModal) return;
        this.state.feedMediaModal.tab = newTab;
        this.state.feedMediaModal.mediaLoading = (newTab === "video" || (newTab === "cert" && !this.isIframeBlockedCertUrl(this.state.feedMediaModal.item.cert_url)));
    }

    onLightboxMediaLoaded() {
        if (this.state.feedMediaModal) {
            this.state.feedMediaModal.mediaLoading = false;
        }
    }

    async onLightboxAddToCart() {
        const m = this.state.feedMediaModal;
        if (!m) return;
        if (m.isCatalogLot && m.rawLot) {
            if (m.rawLot.is_melee) {
                this.closeFeedMediaModal();
                this.openDetail(m.rawLot);
            } else {
                this.toggleSelect(m.rawLot);
                this.closeFeedMediaModal();
            }
        } else {
            await this.addSupplierFeedItemToCart(m.item);
        }
    }

    closeFeedMediaModal() {
        this.state.feedMediaModal = null;
    }

    isDirectVideoUrl(url) {
        if (!url) return false;
        return /\.(mp4|webm|ogg|mov)(\?|$)/i.test(url);
    }

    isDirectImageUrl(url) {
        if (!url) return false;
        return /\.(jpg|jpeg|png|webp|gif)(\?|$)/i.test(url);
    }

    isIframeBlockedCertUrl(url) {
        if (!url) return false;
        if (this.isDirectImageUrl(url)) return false;
        return /(igi\.org|gia\.edu|hrdantwerp\.com|gcalusa\.com)/i.test(url);
    }

    fmtUsd(v) {
        if (!v || Number(v) <= 0) return "Por cotizar";
        return "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 }) + " USD";
    }

    async loadSupplierFeed(append = false) {
        this.state.loadingSupplierFeed = true;
        try {
            const offset = append ? this.state.supplierFeedOffset : 0;
            const res = await this.orm.call("corpdiam.supplier.feed.item", "action_search_feed_items", [{
                ...this.state.supplierFeedFilters,
                offset,
                limit: 60,
            }]);
            const rows = (res && res.items) || [];
            this.state.supplierFeedItems = append ? [...this.state.supplierFeedItems, ...rows] : rows;
            this.state.supplierFeedSources = (res && res.sources) || [];
            this.state.supplierFeedTotal = (res && res.total) || 0;
            this.state.supplierFeedHasMore = Boolean(res && res.has_more);
            this.state.supplierFeedOffset = offset + rows.length;
        } finally {
            this.state.loadingSupplierFeed = false;
        }
    }

    async addSupplierFeedItemToCart(feedItem) {
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.supplier.feed.item", "action_materialize_to_lot", [feedItem.id]);
            const lotId = res.lot_id;
            const lotName = res.lot_name;
            this.state.selected[lotId] = {
                lot_id: lotId,
                name: lotName,
                cert_number: feedItem.cert_number || "",
                shape: feedItem.shape || feedItem.kind_label,
                carat: feedItem.carat || 0,
                color: feedItem.color || "",
                clarity: feedItem.clarity || "",
                qty: 1.0,
                price_unit: 0.0,
                is_melee: false,
                max_qty: 1,
                uom_name: "Unidades",
            };
            this.notification.add(
                _t("Pieza %s (%s) agregada al carrito. Ábrelo para Solicitar Hold o Cotización a Compras.", lotName, feedItem.supplier_name),
                { type: "success" }
            );
        } finally {
            this.state.submitting = false;
        }
    }

    backToSaleOrder() {
        if (!this.saleOrderId) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sale.order",
            res_id: this.saleOrderId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openLotForm(lotId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "stock.lot",
            res_id: lotId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openImportWizard() {
        this.action.doAction("corpdiam_gem_vault.action_corpdiam_gem_import_wizard");
    }

    openNewLot() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "stock.lot",
            views: [[false, "form"]],
            target: "current",
        });
    }

    fmtMoney(val) {
        return new Intl.NumberFormat("es-MX", {
            style: "currency",
            currency: "MXN",
            maximumFractionDigits: 0,
        }).format(Number(val || 0));
    }

    fmtSalePrice(val) {
        const num = Number(val || 0);
        if (num <= 0) return "Por cotizar";
        return this.fmtMoney(num);
    }

    stateBadgeClass(st) {
        if (st === "available") return "text-bg-success";
        if (st === "memo") return "text-bg-primary";
        if (st === "reserved" || st === "hold") return "text-bg-warning";
        if (st === "in_workshop") return "text-bg-info";
        if (st === "sold") return "text-bg-danger";
        return "text-bg-secondary";
    }
}

registry.category("actions").add("corpdiam_gem_vault.catalog_action", GemCatalogAction);
