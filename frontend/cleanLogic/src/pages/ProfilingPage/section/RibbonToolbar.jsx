import React from "react";
import {
  BarChart3,
  Calculator,
  Calendar,
  ChevronDown,
  Copy,
  Database,
  Filter,
  Grid,
  Sigma,
  Trash2,
  TrendingUp,
  Type,
  AlertTriangle,
} from "lucide-react";

const ribbonButtonClass =
  "flex flex-col items-center justify-center gap-1 px-2 py-1 min-w-[64px] h-[68px] bg-white border border-transparent rounded text-[11px] text-[#374151] font-medium transition-colors hover:bg-[#F9FAFB] hover:border-[#E5E7EB] disabled:opacity-40 disabled:cursor-not-allowed";
const ribbonTextButtonClass =
  "px-2 py-1 text-[12px] text-[#374151] bg-white border border-[#E5E7EB] rounded hover:bg-[#F9FAFB] hover:border-[#D1D5DB] disabled:opacity-40 disabled:cursor-not-allowed disabled:bg-transparent disabled:border-transparent";
const ribbonSmallButtonClass =
  "flex items-center gap-1.5 px-2 py-1 bg-white border border-[#E5E7EB] rounded text-[11px] text-[#374151] hover:bg-[#F9FAFB] disabled:opacity-40 disabled:cursor-not-allowed";

const RibbonGroup = ({ title, children }) => (
  <div className="inline-flex flex-col px-3 py-2 border-r border-[#E5E7EB] min-w-[120px]">
    <div className="flex items-start gap-2 min-h-[74px]">{children}</div>
    <div className="mt-1 text-center text-[10px] font-semibold tracking-[0.06em] text-[#6B7280] uppercase">
      {title}
    </div>
  </div>
);

const RibbonButton = ({
  icon: Icon,
  label,
  onClick,
  disabled,
  variant = "large",
}) => {
  if (variant === "small") {
    return (
      <button
        onClick={onClick}
        disabled={disabled}
        className={ribbonSmallButtonClass}
      >
        <Icon className="w-4 h-4" />
        <span>{label}</span>
      </button>
    );
  }
  if (variant === "text") {
    return (
      <button
        onClick={onClick}
        disabled={disabled}
        className={ribbonTextButtonClass}
      >
        {label}
      </button>
    );
  }
  return (
    <button onClick={onClick} disabled={disabled} className={ribbonButtonClass}>
      <Icon className="w-7 h-7 text-[#374151]" />
      <span className="text-center leading-tight max-w-[84px]">{label}</span>
    </button>
  );
};

const RibbonToolbar = ({
  ribbonTab,
  setRibbonTab,
  hasSelection,
  allNumericSelected,
  allDateSelected,
  allTextSelected,
  isLoading,
  applyImpute,
  openRibbonModal,
  outlierIqrAction,
  setOutlierIqrAction,
  outlierZAction,
  setOutlierZAction,
  applyOutliers,
  duplicateScope,
  setDuplicateScope,
  applyDuplicates,
  applyTypeFix,
  applyDeleteColumns,
  applyTypeConversion,
  applyTextTransform,
  applyRenameColumn,
  applyDuplicateColumn,
  applyMergeColumns,
}) => {
  return (
    <div className="mb-6 border border-[#E5E7EB] rounded-xl overflow-hidden bg-[#F3F4F6]">
      <div className="flex items-center gap-0 px-4 bg-white border-b border-[#E5E7EB]">
        {["Clean", "Transform", "Columns"].map((tab) => (
          <button
            key={tab}
            onClick={() => setRibbonTab(tab)}
            className={`px-5 py-2 text-[13px] font-medium border-b-2 transition-colors ${
              ribbonTab === tab
                ? "text-[#2563EB] border-[#2563EB]"
                : "text-[#6B7280] border-transparent hover:text-[#374151] hover:bg-[#F9FAFB]"
            }`}
          >
            {tab.toUpperCase()}
          </button>
        ))}
      </div>
      <div className="px-3 py-2 overflow-x-auto">
        {ribbonTab === "Clean" && (
          <div className="inline-flex min-w-full">
            <RibbonGroup title="Missing Values">
              <RibbonButton
                icon={TrendingUp}
                label="Fill with Mean"
                onClick={() => applyImpute("mean")}
                disabled={!hasSelection || !allNumericSelected || isLoading}
              />
              <RibbonButton
                icon={BarChart3}
                label="Fill with Median"
                onClick={() => applyImpute("median")}
                disabled={!hasSelection || !allNumericSelected || isLoading}
              />
              <RibbonButton
                icon={Calculator}
                label="Fill with Mode"
                onClick={() => applyImpute("mode")}
                disabled={!hasSelection || isLoading}
              />
              <div className="flex flex-col gap-1">
                <RibbonButton
                  icon={Calendar}
                  label="Forward Fill"
                  onClick={() => applyImpute("forward_fill")}
                  disabled={!hasSelection || isLoading}
                  variant="text"
                />
                <RibbonButton
                  icon={Calendar}
                  label="Backward Fill"
                  onClick={() => applyImpute("backward_fill")}
                  disabled={!hasSelection || isLoading}
                  variant="text"
                />
                <RibbonButton
                  icon={Type}
                  label="Fill Constant"
                  onClick={() =>
                    openRibbonModal({
                      title: "Fill with Constant",
                      confirmLabel: "Apply",
                      fields: [
                        { key: "value", label: "Constant value", type: "text" },
                      ],
                      onConfirm: (values) =>
                        applyImpute("constant", {
                          constant_value: values.value,
                        }),
                    })
                  }
                  disabled={!hasSelection || isLoading}
                  variant="small"
                />
              </div>
              <div className="flex flex-col gap-1">
                <RibbonButton
                  icon={Trash2}
                  label="Remove Rows"
                  onClick={() => applyImpute("remove_rows")}
                  disabled={!hasSelection || isLoading}
                />
                <RibbonButton
                  icon={Database}
                  label="KNN Impute"
                  onClick={() =>
                    openRibbonModal({
                      title: "KNN Imputation",
                      confirmLabel: "Apply",
                      fields: [
                        {
                          key: "neighbors",
                          label: "Neighbors",
                          type: "select",
                          options: ["3", "5", "7", "10"],
                        },
                      ],
                      onConfirm: (values) =>
                        applyImpute("knn_impute", {
                          knn_neighbors: Number(values.neighbors),
                        }),
                    })
                  }
                  disabled={!hasSelection || !allNumericSelected || isLoading}
                />
              </div>
            </RibbonGroup>
            <RibbonGroup title="Outliers">
              <div className="flex flex-col gap-1">
                <button
                  onClick={() => applyOutliers(outlierIqrAction)}
                  disabled={!hasSelection || !allNumericSelected || isLoading}
                  className={ribbonButtonClass}
                >
                  <Filter className="w-7 h-7 text-[#374151]" />
                  <span className="text-center leading-tight">
                    Fix with IQR
                  </span>
                </button>
                <div className="flex items-center gap-1 px-1">
                  <select
                    value={outlierIqrAction}
                    onChange={(e) => setOutlierIqrAction(e.target.value)}
                    className="text-[11px] border border-[#E5E7EB] rounded px-2 py-1 bg-white"
                  >
                    <option value="iqr_cap">Cap</option>
                    <option value="iqr_remove">Remove</option>
                    <option value="iqr_winsorize">Winsorize</option>
                    <option value="iqr_ignore">Ignore</option>
                  </select>
                  <ChevronDown className="w-4 h-4 text-[#6B7280]" />
                </div>
              </div>
              <div className="flex flex-col gap-1">
                <button
                  onClick={() => applyOutliers(outlierZAction)}
                  disabled={!hasSelection || !allNumericSelected || isLoading}
                  className={ribbonButtonClass}
                >
                  <Sigma className="w-7 h-7 text-[#374151]" />
                  <span className="text-center leading-tight">
                    Fix with Z-score
                  </span>
                </button>
                <div className="flex items-center gap-1 px-1">
                  <select
                    value={outlierZAction}
                    onChange={(e) => setOutlierZAction(e.target.value)}
                    className="text-[11px] border border-[#E5E7EB] rounded px-2 py-1 bg-white"
                  >
                    <option value="zscore_cap">Cap</option>
                    <option value="zscore_remove">Remove</option>
                    <option value="zscore_winsorize">Winsorize</option>
                    <option value="zscore_ignore">Ignore</option>
                  </select>
                  <ChevronDown className="w-4 h-4 text-[#6B7280]" />
                </div>
              </div>
              <RibbonButton
                icon={AlertTriangle}
                label="Isolation Forest"
                onClick={() => applyOutliers("isolation_forest")}
                disabled={!hasSelection || !allNumericSelected || isLoading}
              />
            </RibbonGroup>
            <RibbonGroup title="Duplicates">
              <div className="flex flex-col gap-2">
                <div className="inline-flex bg-white border border-[#E5E7EB] rounded-md p-0.5">
                  <button
                    onClick={() => setDuplicateScope("all")}
                    className={`px-3 py-1 text-[11px] rounded ${
                      duplicateScope === "all"
                        ? "bg-[#2563EB] text-white"
                        : "text-[#6B7280]"
                    }`}
                  >
                    All Columns
                  </button>
                  <button
                    onClick={() => setDuplicateScope("selected")}
                    className={`px-3 py-1 text-[11px] rounded ${
                      duplicateScope === "selected"
                        ? "bg-[#2563EB] text-white"
                        : "text-[#6B7280]"
                    }`}
                    disabled={!hasSelection}
                  >
                    Selected Columns
                  </button>
                </div>
                <div className="flex flex-wrap gap-1">
                  <RibbonButton
                    icon={Trash2}
                    label="Remove All"
                    onClick={() => applyDuplicates("remove_all")}
                    disabled={
                      (duplicateScope === "selected" && !hasSelection) ||
                      isLoading
                    }
                    variant="small"
                  />
                  <RibbonButton
                    icon={Copy}
                    label="Keep First"
                    onClick={() => applyDuplicates("keep_first")}
                    disabled={
                      (duplicateScope === "selected" && !hasSelection) ||
                      isLoading
                    }
                    variant="small"
                  />
                  <RibbonButton
                    icon={Copy}
                    label="Keep Last"
                    onClick={() => applyDuplicates("keep_last")}
                    disabled={
                      (duplicateScope === "selected" && !hasSelection) ||
                      isLoading
                    }
                    variant="small"
                  />
                  <RibbonButton
                    icon={Filter}
                    label="Mark"
                    onClick={() => applyDuplicates("mark")}
                    disabled={
                      (duplicateScope === "selected" && !hasSelection) ||
                      isLoading
                    }
                    variant="small"
                  />
                </div>
              </div>
            </RibbonGroup>
            <RibbonGroup title="Type Inconsistencies">
              <RibbonButton
                icon={Calculator}
                label="Fix with Mode"
                onClick={() => applyTypeFix({ method: "mode" })}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={TrendingUp}
                label="Fix with Mean"
                onClick={() =>
                  applyTypeFix({ method: "mean", numeric_only: true })
                }
                disabled={!hasSelection || !allNumericSelected || isLoading}
              />
              <RibbonButton
                icon={BarChart3}
                label="Fix with Median"
                onClick={() =>
                  applyTypeFix({ method: "median", numeric_only: true })
                }
                disabled={!hasSelection || !allNumericSelected || isLoading}
              />
              <RibbonButton
                icon={Database}
                label="Clean Numeric"
                onClick={() => applyTypeFix({ numeric_cleanup: true })}
                disabled={!hasSelection || !allNumericSelected || isLoading}
              />
              <RibbonButton
                icon={Type}
                label="Clean Text"
                onClick={() =>
                  openRibbonModal({
                    title: "Clean Text",
                    confirmLabel: "Apply",
                    fields: [
                      { key: "regex", label: "Regex pattern", type: "text" },
                      {
                        key: "replacement",
                        label: "Replacement",
                        type: "text",
                      },
                    ],
                    onConfirm: (values) =>
                      applyTypeFix({
                        text_cleanup: true,
                        text_regex: values.regex,
                        text_replacement: values.replacement,
                      }),
                  })
                }
                disabled={!hasSelection || !allTextSelected || isLoading}
                variant="text"
              />
            </RibbonGroup>
          </div>
        )}
        {ribbonTab === "Transform" && (
          <div className="inline-flex min-w-full">
            <RibbonGroup title="Normalization">
              <RibbonButton
                icon={TrendingUp}
                label="Min-Max"
                onClick={() => {}}
                disabled
              />
              <RibbonButton
                icon={Sigma}
                label="Z-Score"
                onClick={() => {}}
                disabled
              />
              <RibbonButton
                icon={BarChart3}
                label="Robust"
                onClick={() => {}}
                disabled
              />
            </RibbonGroup>
            <RibbonGroup title="Encoding">
              <RibbonButton
                icon={Grid}
                label="One-Hot"
                onClick={() => {}}
                disabled
              />
              <RibbonButton
                icon={Type}
                label="Label"
                onClick={() => {}}
                disabled
              />
              <RibbonButton
                icon={Type}
                label="Ordinal"
                onClick={() => {}}
                disabled
              />
            </RibbonGroup>
            <RibbonGroup title="Text">
              <RibbonButton
                icon={Type}
                label="Uppercase"
                onClick={() => applyTextTransform("uppercase")}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Type}
                label="Lowercase"
                onClick={() => applyTextTransform("lowercase")}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Type}
                label="Trim"
                onClick={() => applyTextTransform("trim")}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Type}
                label="Capitalize"
                onClick={() => applyTextTransform("capitalize")}
                disabled={!hasSelection || isLoading}
              />
            </RibbonGroup>
          </div>
        )}
        {ribbonTab === "Columns" && (
          <div className="inline-flex min-w-full">
            <RibbonGroup title="Operations">
              <RibbonButton
                icon={Type}
                label="Rename"
                onClick={applyRenameColumn}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Trash2}
                label="Delete Column"
                onClick={applyDeleteColumns}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Copy}
                label="Duplicate"
                onClick={applyDuplicateColumn}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Grid}
                label="Merge"
                onClick={applyMergeColumns}
                disabled={!hasSelection || isLoading}
              />
            </RibbonGroup>
            <RibbonGroup title="Type Conversion">
              <RibbonButton
                icon={Calculator}
                label="To Integer"
                onClick={() => applyTypeConversion("Integer")}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Calculator}
                label="To Float"
                onClick={() => applyTypeConversion("Decimal")}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Type}
                label="To String"
                onClick={() => applyTypeConversion("Text")}
                disabled={!hasSelection || isLoading}
              />
              <RibbonButton
                icon={Calendar}
                label="To DateTime"
                onClick={() => applyTypeConversion("DateTime")}
                disabled={!hasSelection || isLoading}
              />
            </RibbonGroup>
          </div>
        )}
      </div>
    </div>
  );
};

export default RibbonToolbar;
