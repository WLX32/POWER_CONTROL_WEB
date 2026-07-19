(function () {
  var api = window.PowerWebApi;

  var pages = {
    control: document.getElementById("controlPage"),
    advanced: document.getElementById("advancedPage"),
    tuning: document.getElementById("tuningPage"),
    logs: document.getElementById("logsPage")
  };
  var navTabs = Array.prototype.slice.call(document.querySelectorAll(".nav-tab"));
  var logTabs = Array.prototype.slice.call(document.querySelectorAll(".log-tab"));
  var actionButtons = Array.prototype.slice.call(document.querySelectorAll("[data-action]"));
  var moduleButtons = Array.prototype.slice.call(document.querySelectorAll("[data-module-action]"));
  var handeyeButtons = Array.prototype.slice.call(document.querySelectorAll("[data-handeye-action]"));

  var stateBadge = document.getElementById("stateBadge");
  var stateTitle = document.getElementById("stateTitle");
  var stateNote = document.getElementById("stateNote");
  var appVersionText = document.getElementById("appVersionText");
  var runtimeText = document.getElementById("runtimeText");
  var containerText = document.getElementById("containerText");
  var dockerText = document.getElementById("dockerText");
  var resultView = document.getElementById("resultView");
  var updatedAt = document.getElementById("updatedAt");
  var refreshButton = document.getElementById("refreshButton");
  var containerQuickSelect = document.getElementById("containerQuickSelect");
  var applySelectedContainerButton = document.getElementById("applySelectedContainerButton");
  var refreshContainersButton = document.getElementById("refreshContainersButton");
  var recentContainers = document.getElementById("recentContainers");
  var containerNameInput = document.getElementById("containerNameInput");
  var containerRepoInput = document.getElementById("containerRepoInput");
  var containerPythonInput = document.getElementById("containerPythonInput");
  var saveSettingsButton = document.getElementById("saveSettingsButton");
  var resetSettingsButton = document.getElementById("resetSettingsButton");
  var tuningModuleSelect = document.getElementById("tuningModuleSelect");
  var tuningGroupSelect = document.getElementById("tuningGroupSelect");
  var tuningActionSelect = document.getElementById("tuningActionSelect");
  var tuningReadButton = document.getElementById("tuningReadButton");
  var tuningApplyButton = document.getElementById("tuningApplyButton");
  var tuningTitle = document.getElementById("tuningTitle");
  var tuningFilePath = document.getElementById("tuningFilePath");
  var tuningNodeName = document.getElementById("tuningNodeName");
  var tuningParameterName = document.getElementById("tuningParameterName");
  var tuningReceipt = document.getElementById("tuningReceipt");
  var tuningValueEditor = document.getElementById("tuningValueEditor");
  var tuningOffsetPanel = document.getElementById("tuningOffsetPanel");
  var tuningOffsetButton = document.getElementById("tuningOffsetButton");
  var tuningOffsetInputs = [
    document.getElementById("tuningOffsetX"),
    document.getElementById("tuningOffsetY"),
    document.getElementById("tuningOffsetZ")
  ];
  var logView = document.getElementById("logView");
  var logSummary = document.getElementById("logSummary");
  var refreshLogsButton = document.getElementById("refreshLogsButton");
  var clearLogsButton = document.getElementById("clearLogsButton");
  var exportLogsButton = document.getElementById("exportLogsButton");
  var exportFullLogsButton = document.getElementById("exportFullLogsButton");
  var exportContainerLogsButton = document.getElementById("exportContainerLogsButton");
  var downloadLink = document.getElementById("downloadLink");
  var advancedSectionSelect = document.getElementById("advancedSectionSelect");
  var advancedSections = Array.prototype.slice.call(document.querySelectorAll("[data-advanced-section]"));
  var advancedSectionStorageKey = "powerWeb.advancedSection";
  var receiptToggle = document.getElementById("receiptToggle");
  var receiptPanels = Array.prototype.slice.call(document.querySelectorAll(".receipt-panel"));
  var receiptStorageKey = "powerWeb.showReceipts";
  var handeyeReceipt = document.getElementById("handeyeReceipt");
  var configSectionSelect = document.getElementById("configSectionSelect");
  var configSections = Array.prototype.slice.call(document.querySelectorAll("[data-config-section]"));
  var configSectionStorageKey = "powerWeb.configSection";
  var refreshConfigButton = document.getElementById("refreshConfigButton");
  var configReceipt = document.getElementById("configReceipt");
  var rosBehaviorDomain = document.getElementById("rosBehaviorDomain");
  var rosNodesDomain = document.getElementById("rosNodesDomain");
  var rosDomainWarning = document.getElementById("rosDomainWarning");
  var rosDomainInput = document.getElementById("rosDomainInput");
  var saveRosDomainButton = document.getElementById("saveRosDomainButton");
  var behaviorTreeSelect = document.getElementById("behaviorTreeSelect");
  var saveBehaviorTreeButton = document.getElementById("saveBehaviorTreeButton");
  var configRobotSnInput = document.getElementById("configRobotSnInput");
  var configRobotCommandTopic = document.getElementById("configRobotCommandTopic");
  var configRobotOrderStatusTopic = document.getElementById("configRobotOrderStatusTopic");
  var configRobotHeartbeatTopic = document.getElementById("configRobotHeartbeatTopic");
  var saveRobotConfigButton = document.getElementById("saveRobotConfigButton");
  var configCameraSnInput = document.getElementById("configCameraSnInput");
  var detectCameraButton = document.getElementById("detectCameraButton");
  var saveCameraConfigButton = document.getElementById("saveCameraConfigButton");
  var cameraDetectResults = document.getElementById("cameraDetectResults");
  var coffeeDrinkGrid = document.getElementById("coffeeDrinkGrid");
  var saveCoffeeDrinksButton = document.getElementById("saveCoffeeDrinksButton");
  var coffeeMachineSnInput = document.getElementById("coffeeMachineSnInput");
  var coffeeMachineBaseUrlInput = document.getElementById("coffeeMachineBaseUrlInput");
  var saveCoffeeMachineButton = document.getElementById("saveCoffeeMachineButton");
  var drinkLabels = {
    americano: "美式",
    espresso: "意式",
    hot_milk: "热牛奶",
    latte: "拿铁",
    cappuccino: "卡布奇诺",
    macchiato: "玛奇朵",
    iced_latte: "冰拿铁",
    iced_milk: "冰牛奶",
    iced_americano: "冰美式",
    iced_macchiato: "冰玛奇朵",
    hot_water: "热水",
    water: "水"
  };
  var drinkKeys = Object.keys(drinkLabels);
  var containerChoicesSignature = "";
  var switchingContainerName = "";
  var latestStatusRequestId = 0;
  var latestSettingsRequestId = 0;

  function advancedSectionExists(value) {
    return advancedSections.some(function (section) {
      return section.dataset.advancedSection === value;
    });
  }

  function loadAdvancedSection() {
    try {
      var value = window.localStorage.getItem(advancedSectionStorageKey) || "modules";
      return advancedSectionExists(value) ? value : "modules";
    } catch (error) {
      return "modules";
    }
  }

  function saveAdvancedSection(value) {
    try {
      window.localStorage.setItem(advancedSectionStorageKey, value);
    } catch (error) {
      return;
    }
  }

  function configSectionExists(value) {
    return configSections.some(function (section) {
      return section.dataset.configSection === value;
    });
  }

  function loadConfigSection() {
    try {
      var value = window.localStorage.getItem(configSectionStorageKey) || "ros-domain";
      return configSectionExists(value) ? value : "ros-domain";
    } catch (error) {
      return "ros-domain";
    }
  }

  function saveConfigSectionChoice(value) {
    try {
      window.localStorage.setItem(configSectionStorageKey, value);
    } catch (error) {
      return;
    }
  }

  function loadReceiptVisibility() {
    try {
      return window.localStorage.getItem(receiptStorageKey) === "1";
    } catch (error) {
      return false;
    }
  }

  function saveReceiptVisibility(value) {
    try {
      window.localStorage.setItem(receiptStorageKey, value ? "1" : "0");
    } catch (error) {
      return;
    }
  }

  var snapshot = {
    status: null,
    pending: "",
    currentPage: "control",
    logTarget: "host",
    receipt: "等待操作...",
    containers: [],
    tuningModules: [],
    tuningActions: [],
    tuningModule: "",
    tuningGroup: "",
    tuningAction: "",
    tuningPayload: null,
    tuningDirty: false,
    tuningEditing: false,
    tuningEditorAction: "",
    tuningReceipt: "请选择动作后读取当前参数。",
    advancedSection: loadAdvancedSection(),
    handeyeReceipt: "等待手眼标定操作。",
    configSection: loadConfigSection(),
    configInfo: null,
    configReceipt: "等待读取配置。",
    detectedCameraSerials: [],
    showReceipts: loadReceiptVisibility()
  };

  var confirmations = {
    start: "确认执行一键开机？",
    "close-window": "确认停止大小脑程序？",
    poweroff: "当前操作会停止程序并关机，是否执行？",
    reboot: "确认停止业务并重启宿主机？",
    "cleanup-shm": "确认清理容器共享内存？"
  };

  function pad(value) {
    value = String(value);
    return value.length < 2 ? "0" + value : value;
  }

  function formatDuration(totalSeconds) {
    totalSeconds = Math.max(0, Number(totalSeconds || 0));
    var hours = pad(Math.floor(totalSeconds / 3600));
    var minutes = pad(Math.floor((totalSeconds % 3600) / 60));
    var seconds = pad(totalSeconds % 60);
    return hours + ":" + minutes + ":" + seconds;
  }

  function pageName(label) {
    return { control: "控制", advanced: "高级", tuning: "调参", logs: "日志" }[label] || label;
  }

  function stateKey(status) {
    if (!status) {
      return "checking";
    }
    if (status.busy) {
      if (status.state === "启动中" || status.state === "检查中") {
        return "starting";
      }
      if (status.state === "停止中" || status.state === "正在关机" || status.state === "正在重启") {
        return "stopping";
      }
      return "busy";
    }
    if (status.state === "正常运行中") {
      return "running";
    }
    if (status.state === "部分运行") {
      return "partial";
    }
    if (status.state === "异常") {
      return "error";
    }
    return "standby";
  }

  function stateCopy(status) {
    if (!status) {
      return { title: "状态读取中", note: "正在读取宿主机和业务容器状态。" };
    }
    if (status.busy) {
      return { title: status.state, note: "当前操作：" + status.busy_action };
    }
    if (status.process_probe && !status.process_probe.ok) {
      return {
        title: "状态探测异常",
        note: status.process_probe.message || "容器进程状态暂时无法确认，请稍后刷新或查看日志。"
      };
    }
    if (status.state === "正常运行中") {
      return { title: "正常运行中", note: "业务程序正在运行。" };
    }
    if (status.state === "部分运行") {
      return { title: "部分运行", note: "仅检测到部分业务程序运行，请查看模块状态和日志。" };
    }
    if (status.state === "异常") {
      return { title: "异常", note: "建议查看步骤回执和日志后再处理。" };
    }
    if (!status.container_runtime || !status.container_runtime.ok) {
      return { title: "宿主机检查异常", note: (status.container_runtime && status.container_runtime.message) || "Docker 状态不可用。" };
    }
    if (!status.container_running) {
      return { title: "待机", note: "业务容器未运行或未启动。" };
    }
    return { title: "待机", note: "业务容器可用，大小脑程序未运行。" };
  }

  function renderModule(key, module) {
    var state = document.getElementById(key + "State");
    var path = document.getElementById(key + "Path");
    if (!state || !module) {
      return;
    }
    if (module.unknown) {
      state.textContent = "探测异常";
    } else {
      state.textContent = module.running ? "运行中" : "已停止";
    }
    state.classList.toggle("is-running", Boolean(module.running) && !module.unknown);
    state.classList.toggle("is-stopped", !module.running && !module.unknown);
    state.classList.toggle("is-unknown", Boolean(module.unknown));
    if (path) {
      path.textContent = module.script_path || "";
    }
  }

  function renderSettings(settings) {
    if (!settings) {
      return;
    }
    if (snapshot.pending === "settings" && switchingContainerName) {
      containerNameInput.value = switchingContainerName;
      return;
    }
    if (document.activeElement !== containerNameInput) {
      containerNameInput.value = settings.container_name || "";
    }
    if (document.activeElement !== containerRepoInput) {
      containerRepoInput.value = settings.container_repo_root || "";
    }
    if (document.activeElement !== containerPythonInput) {
      containerPythonInput.value = settings.container_python || "";
    }
  }

  function renderContainerChoices(settings) {
    var selectedName = switchingContainerName || (settings && settings.container_name) || "";
    var recent = (settings && settings.recent_container_names) || [];
    var containers = Array.isArray(snapshot.containers) ? snapshot.containers.slice() : [];
    var knownNames = {};
    var options = [{ value: "", label: "请选择容器" }];

    containers.forEach(function (container) {
      if (!container || !container.name || knownNames[container.name]) {
        return;
      }
      knownNames[container.name] = true;
      options.push({
        value: container.name,
        label: container.name + (container.running ? " [运行中]" : " [已停止]")
      });
    });

    recent.forEach(function (name) {
      if (!name || knownNames[name]) {
        return;
      }
      knownNames[name] = true;
      options.push({ value: name, label: name + " [最近使用]" });
    });

    if (selectedName && !knownNames[selectedName]) {
      options.push({ value: selectedName, label: selectedName + " [当前配置]" });
    }

    var signature = options.map(function (option) {
      return option.value + ":" + option.label;
    }).join("|");
    if (document.activeElement !== containerQuickSelect && signature !== containerChoicesSignature) {
      containerQuickSelect.innerHTML = "";
      options.forEach(function (option) {
        var node = document.createElement("option");
        node.value = option.value;
        node.textContent = option.label;
        containerQuickSelect.appendChild(node);
      });
      containerChoicesSignature = signature;
    }
    if (document.activeElement !== containerQuickSelect) {
      containerQuickSelect.value = selectedName;
    }

    recentContainers.innerHTML = "";
    if (!recent.length) {
      recentContainers.textContent = "暂无";
      return;
    }
    recent.forEach(function (name) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "chip-button" + (name === selectedName ? " is-active" : "");
      button.textContent = name;
      button.addEventListener("click", function () {
        applyContainerName(name);
      });
      recentContainers.appendChild(button);
    });
  }

  function selectedTuningAction() {
    var selected = snapshot.tuningAction || (tuningActionSelect && tuningActionSelect.value) || "";
    for (var index = 0; index < snapshot.tuningActions.length; index += 1) {
      if (snapshot.tuningActions[index].id === selected) {
        return snapshot.tuningActions[index];
      }
    }
    return null;
  }

  function selectedTuningModule() {
    var selected = snapshot.tuningModule || (tuningModuleSelect && tuningModuleSelect.value) || "";
    for (var index = 0; index < snapshot.tuningModules.length; index += 1) {
      if (snapshot.tuningModules[index].id === selected) {
        return snapshot.tuningModules[index];
      }
    }
    return null;
  }

  function selectedTuningGroup() {
    var module = selectedTuningModule();
    var selected = snapshot.tuningGroup || (tuningGroupSelect && tuningGroupSelect.value) || "";
    var groups = (module && module.groups) || [];
    for (var index = 0; index < groups.length; index += 1) {
      if (groups[index].id === selected) {
        return groups[index];
      }
    }
    return null;
  }

  function renderOptions(select, items, selectedValue, labelBuilder) {
    select.innerHTML = "";
    items.forEach(function (item) {
      var option = document.createElement("option");
      option.value = item.id;
      option.textContent = labelBuilder ? labelBuilder(item) : item.label;
      select.appendChild(option);
    });
    select.value = selectedValue || "";
  }

  function renderTuningChoices() {
    if (!tuningActionSelect) {
      return;
    }
    if (!snapshot.tuningModule && snapshot.tuningModules.length) {
      snapshot.tuningModule = snapshot.tuningModules[0].id;
    }
    var module = selectedTuningModule();
    var groups = (module && module.groups) || [];
    if (snapshot.tuningGroup && !selectedTuningGroup()) {
      snapshot.tuningGroup = "";
    }
    if (!snapshot.tuningGroup && groups.length) {
      snapshot.tuningGroup = groups[0].id;
    }
    var group = selectedTuningGroup();
    snapshot.tuningActions = (group && group.actions) || [];
    if (snapshot.tuningAction && !selectedTuningAction()) {
      snapshot.tuningAction = "";
    }
    if (!snapshot.tuningAction && snapshot.tuningActions.length) {
      snapshot.tuningAction = snapshot.tuningActions[0].id;
    }
    renderOptions(tuningModuleSelect, snapshot.tuningModules, snapshot.tuningModule);
    renderOptions(tuningGroupSelect, groups, snapshot.tuningGroup);
    renderOptions(tuningActionSelect, snapshot.tuningActions, snapshot.tuningAction, function (action) {
      return action.label;
    });
  }

  function valueLabel(action, columnIndex) {
    if (action && Array.isArray(action.value_labels) && action.value_labels[columnIndex]) {
      return action.value_labels[columnIndex];
    }
    if (action && action.parameter_type === "joint_list") {
      return "J" + (columnIndex + 1);
    }
    if (action && action.parameter_type === "scalar") {
      return "值";
    }
    return ["x", "y", "z"][columnIndex] || ("v" + (columnIndex + 1));
  }

  function valueDescription(action, columnIndex) {
    var descriptions = action && action.value_descriptions;
    if (Array.isArray(descriptions) && descriptions[columnIndex]) {
      var meta = descriptions[columnIndex];
      var pieces = [];
      if (meta.description) {
        pieces.push(meta.description);
      }
      if (meta.unit || action.unit) {
        pieces.push("单位 " + (meta.unit || action.unit));
      }
      return pieces.join(" · ");
    }
    if (action && action.parameter_type === "joint_list") {
      return "第 " + (columnIndex + 1) + " 轴关节角 · 单位 deg";
    }
    if (action && action.parameter_type === "xyz_matrix") {
      return (["x+ 深，x- 浅", "y+ 左，y- 右", "z+ 上，z- 下"][columnIndex] || "") + " · 单位 m";
    }
    return action && action.unit ? "单位 " + action.unit : "";
  }

  function rangeText(action) {
    if (!action || action.value_min == null || action.value_max == null) {
      return "";
    }
    return "范围 " + action.value_min + " ~ " + action.value_max + (action.unit ? " " + action.unit : "");
  }

  function clearTuningEditState() {
    snapshot.tuningDirty = false;
    snapshot.tuningEditing = false;
    snapshot.tuningEditorAction = "";
  }

  function markTuningDirty(message) {
    snapshot.tuningDirty = true;
    snapshot.tuningReceipt = message || "有未保存的调参修改，请确认后应用保存。";
    if (tuningReceipt) {
      tuningReceipt.textContent = snapshot.tuningReceipt;
    }
    updateButtons();
  }

  function confirmDiscardTuningChanges() {
    if (!snapshot.tuningDirty) {
      return true;
    }
    return window.confirm("当前调参有未保存修改，确认放弃并切换/重新读取？");
  }

  function numericInput(value, rowIndex, columnIndex) {
    var input = document.createElement("input");
    input.type = "text";
    input.inputMode = "decimal";
    input.autocomplete = "off";
    input.value = value == null ? "" : String(value);
    input.dataset.tuningRow = String(rowIndex);
    input.dataset.tuningCol = String(columnIndex);
    input.addEventListener("focus", function () {
      snapshot.tuningEditing = true;
    });
    input.addEventListener("blur", function () {
      snapshot.tuningEditing = false;
    });
    input.addEventListener("input", function () {
      markTuningDirty();
    });
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        applyTuning();
      }
    });
    return input;
  }

  function renderTuningHelp(action) {
    var help = document.createElement("div");
    help.className = "tuning-help";
    var title = document.createElement("strong");
    title.textContent = action.coordinate || "参数说明";
    var copy = document.createElement("span");
    copy.textContent = [action.parameter_help || action.description || "", rangeText(action)].filter(Boolean).join(" · ");
    help.appendChild(title);
    help.appendChild(copy);
    return help;
  }

  function renderCurrentPoseButton(action) {
    if (!action || action.parameter_type !== "joint_list" || !action.current_pose_supported) {
      return null;
    }
    var bar = document.createElement("div");
    bar.className = "tuning-current-pose";
    var button = document.createElement("button");
    button.type = "button";
    button.className = "button secondary";
    button.dataset.tuningCurrentPose = "1";
    button.textContent = "读取当前" + (action.current_pose_arm === "right" ? "右" : "左") + "臂关节值";
    button.addEventListener("click", readCurrentArmPose);
    var note = document.createElement("span");
    note.textContent = "只填入页面，不会自动保存到配置。";
    bar.appendChild(button);
    bar.appendChild(note);
    return bar;
  }

  function renderTuningRow(action, row, rowIndex, labelText) {
    var rowNode = document.createElement("div");
    rowNode.className = "tuning-row";
    rowNode.style.setProperty("--tuning-column-count", String(Math.max(row.length, 1)));
    var label = document.createElement("span");
    label.className = "tuning-row-label";
    label.textContent = labelText || (action.parameter_type === "scalar" ? "参数" : "第 " + (rowIndex + 1) + " 组");
    rowNode.appendChild(label);
    row.forEach(function (value, columnIndex) {
      var field = document.createElement("label");
      field.className = "tuning-value-field";
      var fieldLabel = document.createElement("span");
      fieldLabel.textContent = valueLabel(action, columnIndex);
      var fieldHelp = document.createElement("small");
      fieldHelp.className = "tuning-value-help";
      fieldHelp.textContent = valueDescription(action, columnIndex);
      field.appendChild(fieldLabel);
      field.appendChild(numericInput(value, rowIndex, columnIndex));
      field.appendChild(fieldHelp);
      rowNode.appendChild(field);
    });
    return rowNode;
  }

  function renderGroupedTuningRows(action, rows, table) {
    var rendered = {};
    (action.row_groups || []).forEach(function (group) {
      var start = Number(group.start);
      var count = Number(group.count);
      if (!Number.isInteger(start) || !Number.isInteger(count) || count <= 0 || !rows[start]) {
        return;
      }
      var groupNode = document.createElement("div");
      groupNode.className = "tuning-row-group";
      var title = document.createElement("div");
      title.className = "tuning-row-group-title";
      title.textContent = (group.label || group.key || "饮品") + (group.key ? " (" + group.key + ")" : "");
      groupNode.appendChild(title);
      for (var offset = 0; offset < count; offset += 1) {
        var rowIndex = start + offset;
        if (!rows[rowIndex]) {
          continue;
        }
        rendered[rowIndex] = true;
        groupNode.appendChild(renderTuningRow(action, rows[rowIndex], rowIndex, "第 " + (offset + 1) + "/" + count + " 组"));
      }
      table.appendChild(groupNode);
    });
    rows.forEach(function (row, rowIndex) {
      if (!rendered[rowIndex]) {
        table.appendChild(renderTuningRow(action, row, rowIndex));
      }
    });
  }

  function renderTuningValueEditor(action, payload) {
    var sameEditor = action && snapshot.tuningEditorAction === action.id && tuningValueEditor.querySelector("[data-tuning-editor-body]");
    if ((snapshot.tuningDirty || snapshot.tuningEditing) && sameEditor) {
      return;
    }
    tuningValueEditor.innerHTML = "";
    snapshot.tuningEditorAction = action ? action.id : "";
    var rows = payload && Array.isArray(payload.rows) ? payload.rows : [];
    if (!action) {
      tuningValueEditor.textContent = "请选择动作";
      tuningOffsetPanel.hidden = true;
      return;
    }
    tuningOffsetPanel.hidden = action.parameter_type !== "xyz_matrix";
    var body = document.createElement("div");
    body.dataset.tuningEditorBody = "1";
    body.className = "tuning-editor-body";
    body.appendChild(renderTuningHelp(action));
    var currentPose = renderCurrentPoseButton(action);
    if (currentPose) {
      body.appendChild(currentPose);
    }
    if (!rows.length) {
      var empty = document.createElement("p");
      empty.className = "tuning-empty";
      empty.textContent = "点击读取当前参数";
      body.appendChild(empty);
      tuningValueEditor.appendChild(body);
      return;
    }
    var table = document.createElement("div");
    table.className = "tuning-table";
    if (Array.isArray(action.row_groups) && action.row_groups.length) {
      renderGroupedTuningRows(action, rows, table);
    } else {
      rows.forEach(function (row, rowIndex) {
        table.appendChild(renderTuningRow(action, row, rowIndex));
      });
    }
    body.appendChild(table);
    tuningValueEditor.appendChild(body);
  }

  function renderTuningPanel() {
    var action = selectedTuningAction();
    var payload = snapshot.tuningPayload;
    var activePayload = payload && action && payload.id === action.id ? payload : null;
    renderTuningChoices();

    if (!action) {
      tuningTitle.textContent = "未配置调参动作";
      tuningFilePath.textContent = "--";
      tuningNodeName.textContent = "--";
      tuningParameterName.textContent = "--";
      renderTuningValueEditor(null, null);
      tuningReceipt.textContent = snapshot.tuningReceipt;
      return;
    }

    tuningTitle.textContent = action.label;
    tuningFilePath.textContent = (activePayload && activePayload.file_path) || action.host_file_path || action.file_path || "--";
    tuningNodeName.textContent = action.node_name || "--";
    tuningParameterName.textContent = (action.parameter_name || "approach_distance") + " · " + (action.parameter_type || "xyz_matrix") + " · " + (action.unit || "无单位");
    tuningReceipt.textContent = snapshot.tuningReceipt;
    renderTuningValueEditor(action, activePayload);
  }

  function updateButtons() {
    var status = snapshot.status || {};
    var busy = Boolean(snapshot.pending || status.busy);
    refreshButton.disabled = busy;
    containerQuickSelect.disabled = busy;
    applySelectedContainerButton.disabled = busy;
    refreshContainersButton.disabled = busy;
    saveSettingsButton.disabled = busy;
    resetSettingsButton.disabled = busy;
    actionButtons.forEach(function (button) {
      button.disabled = busy;
      button.classList.toggle("is-busy", snapshot.pending === button.dataset.action);
    });
    moduleButtons.forEach(function (button) {
      button.disabled = busy;
    });
    handeyeButtons.forEach(function (button) {
      button.disabled = busy;
    });
    refreshLogsButton.disabled = busy;
    clearLogsButton.disabled = busy;
    exportLogsButton.disabled = busy;
    exportFullLogsButton.disabled = busy;
    exportContainerLogsButton.disabled = busy;
    refreshConfigButton.disabled = busy;
    configSectionSelect.disabled = busy;
    saveRobotConfigButton.disabled = busy;
    detectCameraButton.disabled = busy;
    saveCameraConfigButton.disabled = busy;
    saveCoffeeDrinksButton.disabled = busy;
    saveCoffeeMachineButton.disabled = busy;
    if (tuningActionSelect) {
      tuningModuleSelect.disabled = busy;
      tuningGroupSelect.disabled = busy;
      tuningActionSelect.disabled = busy;
      tuningReadButton.disabled = busy || !snapshot.tuningAction;
      tuningApplyButton.disabled = busy || !snapshot.tuningAction;
      Array.prototype.slice.call(tuningValueEditor.querySelectorAll("input")).forEach(function (input) {
        input.disabled = busy || !snapshot.tuningAction;
      });
      Array.prototype.slice.call(tuningValueEditor.querySelectorAll("[data-tuning-current-pose]")).forEach(function (button) {
        button.disabled = busy || !snapshot.tuningAction;
      });
      tuningOffsetInputs.forEach(function (input) {
        input.disabled = busy || !snapshot.tuningAction;
      });
      tuningOffsetButton.disabled = busy || !snapshot.tuningAction;
    }
  }

  function updateReceiptPanels() {
    receiptPanels.forEach(function (panel) {
      panel.classList.toggle("is-hidden", !snapshot.showReceipts);
    });
    if (receiptToggle) {
      receiptToggle.checked = snapshot.showReceipts;
    }
  }

  function updateAdvancedSections() {
    advancedSections.forEach(function (section) {
      section.classList.toggle("is-hidden", section.dataset.advancedSection !== snapshot.advancedSection);
    });
    if (advancedSectionSelect) {
      advancedSectionSelect.value = snapshot.advancedSection;
    }
  }

  function updateConfigSections() {
    configSections.forEach(function (section) {
      section.classList.toggle("is-hidden", section.dataset.configSection !== snapshot.configSection);
    });
    if (configSectionSelect) {
      configSectionSelect.value = snapshot.configSection;
    }
  }

  function setInputValue(input, value) {
    if (!input || document.activeElement === input) {
      return;
    }
    input.value = value == null ? "" : String(value);
  }

  function updateRobotTopicPreview() {
    var robotSn = configRobotSnInput ? configRobotSnInput.value.trim() : "";
    var prefix = robotSn ? "robots/" + robotSn : "robots/<SN>";
    if (configRobotCommandTopic) {
      configRobotCommandTopic.textContent = prefix + "/command/v1";
    }
    if (configRobotOrderStatusTopic) {
      configRobotOrderStatusTopic.textContent = prefix + "/order_status/v1";
    }
    if (configRobotHeartbeatTopic) {
      configRobotHeartbeatTopic.textContent = prefix + "/heartbeat";
    }
  }

  function renderDrinkInputs(drinkIds) {
    if (!coffeeDrinkGrid) {
      return;
    }
    if (!coffeeDrinkGrid.children.length) {
      drinkKeys.forEach(function (key) {
        var label = document.createElement("label");
        var title = document.createElement("span");
        var input = document.createElement("input");
        title.textContent = drinkLabels[key] + " (" + key + ")";
        input.type = "number";
        input.step = "1";
        input.inputMode = "numeric";
        input.dataset.drinkKey = key;
        label.appendChild(title);
        label.appendChild(input);
        coffeeDrinkGrid.appendChild(label);
      });
    }
    Array.prototype.slice.call(coffeeDrinkGrid.querySelectorAll("input[data-drink-key]")).forEach(function (input) {
      var key = input.dataset.drinkKey;
      setInputValue(input, drinkIds && drinkIds[key] != null ? drinkIds[key] : "");
    });
  }

  function renderCameraDetectResults() {
    if (!cameraDetectResults) {
      return;
    }
    cameraDetectResults.innerHTML = "";
    (snapshot.detectedCameraSerials || []).forEach(function (serial) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "chip-button";
      button.textContent = serial;
      button.addEventListener("click", function () {
        configCameraSnInput.value = serial;
      });
      cameraDetectResults.appendChild(button);
    });
  }

  function renderBehaviorTreeSelect(behaviorTree) {
    if (!behaviorTreeSelect) {
      return;
    }
    var options = Array.isArray(behaviorTree.options) ? behaviorTree.options : [];
    var active = behaviorTree.active || "";
    if (options.length && document.activeElement !== behaviorTreeSelect) {
      behaviorTreeSelect.innerHTML = "";
      options.forEach(function (option) {
        var node = document.createElement("option");
        node.value = option.id;
        node.textContent = option.label || option.id;
        behaviorTreeSelect.appendChild(node);
      });
      if (active && !options.some(function (option) { return option.id === active; })) {
        var fallback = document.createElement("option");
        fallback.value = active;
        fallback.textContent = active + " [当前配置]";
        behaviorTreeSelect.appendChild(fallback);
      }
    }
    if (active && document.activeElement !== behaviorTreeSelect) {
      behaviorTreeSelect.value = active;
    }
  }

  function renderConfigInfo() {
    updateConfigSections();
    var info = snapshot.configInfo || {};
    var ros = info.ros_domain || {};
    var behaviorTree = info.behavior_tree || {};
    var robot = info.robot || {};
    var camera = info.camera || {};
    var coffeeDrinks = info.coffee_drinks || {};
    var coffeeMachine = info.coffee_machine || {};
    if (rosBehaviorDomain) {
      rosBehaviorDomain.textContent = (ros.behavior && ros.behavior.value) || "--";
    }
    if (rosNodesDomain) {
      rosNodesDomain.textContent = (ros.ros_nodes && ros.ros_nodes.value) || "--";
    }
    if (rosDomainWarning) {
      rosDomainWarning.textContent = ros.warning || "一致";
    }
    setInputValue(rosDomainInput, (ros.behavior && ros.behavior.value) || (ros.ros_nodes && ros.ros_nodes.value) || "");
    renderBehaviorTreeSelect(behaviorTree);
    setInputValue(configRobotSnInput, robot.device_id || "");
    updateRobotTopicPreview();
    setInputValue(configCameraSnInput, camera.head_serial_num || "");
    renderDrinkInputs(coffeeDrinks.drink_ids || {});
    setInputValue(coffeeMachineSnInput, coffeeMachine.sn || "");
    setInputValue(coffeeMachineBaseUrlInput, coffeeMachine.base_url || "");
    renderCameraDetectResults();
    if (configReceipt) {
      configReceipt.textContent = snapshot.configReceipt;
    }
  }

  function renderHandeyeInfo() {
    if (handeyeReceipt) {
      handeyeReceipt.textContent = snapshot.handeyeReceipt;
    }
  }

  function render() {
    var status = snapshot.status;
    var copy = stateCopy(status);
    document.body.setAttribute("data-state", stateKey(status));
    stateBadge.textContent = status ? status.state : "加载中";
    stateTitle.textContent = copy.title;
    stateNote.textContent = copy.note;
    if (appVersionText) {
      appVersionText.textContent = status && status.app_version ? "v" + status.app_version : "v--";
    }
    runtimeText.textContent = formatDuration(status && status.runtime_seconds);
    containerText.textContent = (status && status.container_name) || "--";
    dockerText.textContent = status && status.container_running ? "运行中" : "未运行";
    resultView.textContent = snapshot.receipt;
    updatedAt.textContent = status ? "更新于 " + new Date().toLocaleTimeString() : "尚未更新";

    if (status && status.modules) {
      renderModule("cerebellum", status.modules.cerebellum);
      renderModule("brain", status.modules.brain);
    }
    renderSettings(status && status.settings);
    renderContainerChoices(status && status.settings);
    renderTuningPanel();
    updateAdvancedSections();
    renderConfigInfo();
    renderHandeyeInfo();
    updateReceiptPanels();
    updateButtons();
  }

  function renderLogs(payload) {
    var logs = payload && payload.logs;
    var lines = [];
    if (Array.isArray(logs)) {
      logs.forEach(function (entry) {
        if (typeof entry === "object") {
          lines.push("[" + (entry.timestamp || "--") + "] " + (entry.level || "info").toUpperCase() + " " + (entry.message || ""));
        } else {
          lines.push(String(entry));
        }
      });
    } else if (logs && typeof logs === "object") {
      Object.keys(logs).forEach(function (key) {
        lines.push("===== " + key + " =====");
        var value = logs[key] || [];
        if (Array.isArray(value)) {
          value.forEach(function (item) {
            if (typeof item === "object") {
              lines.push("[" + (item.timestamp || "--") + "] " + (item.level || "info").toUpperCase() + " " + (item.message || ""));
            } else {
              lines.push("[" + key + "] " + String(item));
            }
          });
        } else {
          lines.push(String(value));
        }
      });
    }
    logView.textContent = lines.length ? lines.join("\n") : "暂无日志";
    logSummary.textContent = "当前视图：" + ({ host: "宿主机" }[snapshot.logTarget] || snapshot.logTarget);
  }

  function applyStatusPayload(status, options) {
    options = options || {};
    if (!status) {
      return;
    }
    snapshot.status = status;
    if (status.last_result && !snapshot.pending && !options.skipLastResult) {
      snapshot.receipt = JSON.stringify(status.last_result, null, 2);
    }
    render();
  }

  function applyContainerListPayload(payload) {
    if (!payload) {
      return;
    }
    if (Array.isArray(payload)) {
      snapshot.containers = payload;
    } else if (Array.isArray(payload.containers)) {
      snapshot.containers = payload.containers;
    }
  }

  function refreshStatus(options) {
    options = options || {};
    if (snapshot.pending === "settings" && !options.force) {
      return Promise.resolve(null);
    }
    var requestId = ++latestStatusRequestId;
    return api.getStatus()
      .then(function (status) {
        if (requestId !== latestStatusRequestId) {
          return null;
        }
        applyStatusPayload(status, options);
        return status;
      })
      .catch(function (error) {
        if (requestId !== latestStatusRequestId) {
          return null;
        }
        snapshot.receipt = error.message;
        render();
        return null;
      });
  }

  function refreshContainers() {
    return api.getContainers()
      .then(function (payload) {
        applyContainerListPayload(payload);
        render();
      })
      .catch(function () {
        snapshot.containers = [];
        render();
      });
  }

  function refreshTuningActions() {
    return api.getTuningModules()
      .then(function (payload) {
        snapshot.tuningModules = payload.modules || [];
        if (!snapshot.tuningModule && snapshot.tuningModules.length) {
          snapshot.tuningModule = snapshot.tuningModules[0].id;
        }
        var module = selectedTuningModule();
        var groups = (module && module.groups) || [];
        if (!snapshot.tuningGroup && groups.length) {
          snapshot.tuningGroup = groups[0].id;
        }
        var group = selectedTuningGroup();
        snapshot.tuningActions = (group && group.actions) || [];
        if (!snapshot.tuningAction && snapshot.tuningActions.length) {
          snapshot.tuningAction = snapshot.tuningActions[0].id;
        }
        render();
        if (snapshot.tuningAction) {
          return refreshTuningValue({ skipDiscardConfirm: true });
        }
        return null;
      })
      .catch(function (error) {
        snapshot.tuningModules = [];
        snapshot.tuningActions = [];
        snapshot.tuningPayload = null;
        snapshot.tuningReceipt = error.message;
        render();
      });
  }

  function refreshTuningValue(options) {
    options = options || {};
    if (!snapshot.tuningAction) {
      snapshot.tuningReceipt = "请先选择动作";
      render();
      return Promise.resolve();
    }
    if (!options.skipDiscardConfirm && !confirmDiscardTuningChanges()) {
      render();
      return Promise.resolve();
    }
    clearTuningEditState();
    snapshot.tuningReceipt = "正在读取当前参数...";
    render();
    return api.getTuningGroupAction(snapshot.tuningModule, snapshot.tuningGroup, snapshot.tuningAction)
      .then(function (payload) {
        clearTuningEditState();
        snapshot.tuningPayload = payload;
        snapshot.tuningReceipt = JSON.stringify(payload, null, 2);
        render();
      })
      .catch(function (error) {
        clearTuningEditState();
        snapshot.tuningPayload = null;
        snapshot.tuningReceipt = error.message;
        render();
      });
  }

  function refreshConfigInfo() {
    snapshot.configReceipt = "正在读取配置...";
    render();
    return api.getConfigInfo()
      .then(function (payload) {
        snapshot.configInfo = payload;
        snapshot.configReceipt = JSON.stringify(payload, null, 2);
        render();
      })
      .catch(function (error) {
        snapshot.configReceipt = error.message;
        render();
      });
  }

  function recordConfigResult(result) {
    snapshot.configInfo = result;
    snapshot.configReceipt = JSON.stringify(result, null, 2);
    snapshot.receipt = snapshot.configReceipt;
  }

  function submitConfigSection(section, payload, pendingName) {
    snapshot.pending = pendingName || ("config-" + section);
    snapshot.configReceipt = "正在写入配置...";
    render();
    api.updateConfigInfo(section, payload)
      .then(recordConfigResult)
      .catch(function (error) {
        snapshot.configReceipt = error.message;
        snapshot.receipt = error.message;
      })
      .then(function () {
        snapshot.pending = "";
        render();
      });
  }

  function saveRobotConfig() {
    submitConfigSection("robot", { robot_sn: configRobotSnInput.value.trim() });
  }

  function saveRosDomainConfig() {
    submitConfigSection("ros-domain", { ros_domain_id: rosDomainInput.value.trim() });
  }

  function saveBehaviorTreeConfig() {
    submitConfigSection("behavior-tree", { active: behaviorTreeSelect.value });
  }

  function saveCameraConfig() {
    submitConfigSection("camera", { head_serial_num: configCameraSnInput.value.trim() });
  }

  function detectCameras() {
    snapshot.pending = "config-detect-camera";
    snapshot.configReceipt = "正在检测相机...";
    render();
    api.detectConfigCameras()
      .then(function (result) {
        snapshot.detectedCameraSerials = result.serials || [];
        snapshot.configReceipt = JSON.stringify(result, null, 2);
      })
      .catch(function (error) {
        snapshot.detectedCameraSerials = [];
        snapshot.configReceipt = error.message;
      })
      .then(function () {
        snapshot.pending = "";
        render();
      });
  }

  function saveCoffeeDrinks() {
    var drinkIds = {};
    Array.prototype.slice.call(coffeeDrinkGrid.querySelectorAll("input[data-drink-key]")).forEach(function (input) {
      drinkIds[input.dataset.drinkKey] = Number(input.value);
    });
    if (Object.keys(drinkIds).some(function (key) { return !Number.isInteger(drinkIds[key]); })) {
      snapshot.configReceipt = "饮品 ID 必须是整数";
      render();
      return;
    }
    submitConfigSection("coffee-drinks", { drink_ids: drinkIds });
  }

  function saveCoffeeMachineConfig() {
    submitConfigSection("coffee-machine", {
      sn: coffeeMachineSnInput.value.trim(),
      base_url: coffeeMachineBaseUrlInput.value.trim()
    });
  }

  function refreshLogs() {
    return api.getLogs(snapshot.logTarget)
      .then(renderLogs)
      .catch(function (error) {
        logView.textContent = error.message;
      });
  }

  function actionErrorPayload(error) {
    if (error && error.payload && typeof error.payload === "object") {
      return error.payload;
    }
    try {
      return JSON.parse(error.message || "{}");
    } catch (parseError) {
      return {};
    }
  }

  function actionErrorText(error) {
    var payload = actionErrorPayload(error);
    return payload && Object.keys(payload).length ? JSON.stringify(payload, null, 2) : error.message;
  }

  function recordActionResult(result) {
    snapshot.receipt = JSON.stringify(result, null, 2);
    if (result.archive_name) {
      showDownload(result.archive_name);
    }
  }

  function tuningValuesFromInputs() {
    var rows = [];
    Array.prototype.slice.call(tuningValueEditor.querySelectorAll("input[data-tuning-row]")).forEach(function (input) {
      var rowIndex = Number(input.dataset.tuningRow);
      var colIndex = Number(input.dataset.tuningCol);
      if (!rows[rowIndex]) {
        rows[rowIndex] = [];
      }
      var rawValue = input.value.trim();
      rows[rowIndex][colIndex] = rawValue === "" ? NaN : Number(rawValue);
    });
    return rows;
  }

  function applyTuningOffset() {
    var action = selectedTuningAction();
    if (!action || action.parameter_type !== "xyz_matrix") {
      return;
    }
    var deltas = tuningOffsetInputs.map(function (input) {
      var rawValue = input.value.trim();
      return rawValue === "" ? 0 : Number(rawValue);
    });
    if (deltas.some(function (value) { return !Number.isFinite(value); })) {
      snapshot.tuningReceipt = "整体偏移值必须是数字";
      render();
      return;
    }
    Array.prototype.slice.call(tuningValueEditor.querySelectorAll("input[data-tuning-row]")).forEach(function (input) {
      var colIndex = Number(input.dataset.tuningCol);
      var base = Number(input.value);
      if (Number.isFinite(base) && Number.isFinite(deltas[colIndex])) {
        input.value = String(Number((base + deltas[colIndex]).toFixed(6)));
      }
    });
    markTuningDirty("已应用整体偏移，尚未保存到配置。请确认后点击应用修改。");
  }

  function readCurrentArmPose() {
    var action = selectedTuningAction();
    if (!action || action.parameter_type !== "joint_list") {
      snapshot.tuningReceipt = "当前动作不支持读取手臂关节值";
      render();
      return;
    }
    if (!confirmDiscardTuningChanges()) {
      render();
      return;
    }
    clearTuningEditState();
    snapshot.pending = "tuning-pose-" + action.id;
    snapshot.tuningReceipt = "正在读取当前手臂关节值...";
    render();
    api.readCurrentArmPose(action.id)
      .then(function (result) {
        clearTuningEditState();
        snapshot.tuningPayload = result;
        snapshot.tuningReceipt = JSON.stringify(result, null, 2);
        render();
        markTuningDirty("已填入当前手臂关节值，尚未保存到配置。请确认后点击应用修改。");
      })
      .catch(function (error) {
        clearTuningEditState();
        snapshot.tuningReceipt = error.message;
      })
      .then(function () {
        snapshot.pending = "";
        render();
      });
  }

  function applyTuning() {
    var action = selectedTuningAction();
    if (!action) {
      snapshot.tuningReceipt = "请先选择动作";
      render();
      return;
    }
    var values = tuningValuesFromInputs();
    if (!values.length || values.some(function (row) {
      return !Array.isArray(row) || row.some(function (value) { return !Number.isFinite(value); });
    })) {
      snapshot.tuningReceipt = "所有参数都必须是数字";
      render();
      return;
    }
    if (!window.confirm("确认写入 " + action.label + " 的参数？")) {
      return;
    }
    snapshot.pending = "tuning-" + action.id;
    snapshot.tuningReceipt = "正在写入参数...";
    render();
    api.updateTuningGroupAction(action.device_id, action.group_id, action.id, { rows: values })
      .then(function (result) {
        clearTuningEditState();
        snapshot.tuningPayload = result;
        snapshot.tuningReceipt = JSON.stringify(result, null, 2);
      })
      .catch(function (error) {
        snapshot.tuningReceipt = error.message;
      })
      .then(function () {
        snapshot.pending = "";
        render();
        return Promise.all([refreshStatus(), refreshLogs()]);
      });
  }

  function invokeAction(action, payload, options) {
    payload = payload || {};
    options = options || {};
    var message = confirmations[action];
    if (!options.skipConfirm && message && !window.confirm(message)) {
      return;
    }
    snapshot.pending = action;
    snapshot.receipt = "正在执行 " + action + " ...";
    render();
    api.postAction(action, payload)
      .then(recordActionResult)
      .catch(function (error) {
        var errorPayload = actionErrorPayload(error);
        if (action === "start" && errorPayload.reason === "audio_bootstrap_confirmation_required") {
          snapshot.receipt = JSON.stringify(errorPayload, null, 2);
          render();
          if (window.confirm("音响/麦克风启动异常，请排查硬件连接。是否仍然继续启动？")) {
            snapshot.receipt = "已确认忽略音响/麦克风异常，继续启动大小脑...";
            render();
            return api.postAction(action, { ignore_audio_error: true })
              .then(recordActionResult)
              .catch(function (retryError) {
                snapshot.receipt = actionErrorText(retryError);
              });
          }
          return;
        }
        snapshot.receipt = actionErrorText(error);
      })
      .then(function () {
        snapshot.pending = "";
        render();
        return Promise.all([refreshStatus(), refreshLogs()]);
      });
  }

  function invokeModule(module, action) {
    var label = module === "brain" ? "大脑" : "小脑";
    var verb = action === "start" ? "启动" : "停止";
    if (!window.confirm("确认" + verb + label + "？")) {
      return;
    }
    snapshot.pending = module + "-" + action;
    snapshot.receipt = "正在" + verb + label + " ...";
    render();
    var request = action === "start" ? api.startModule(module) : api.stopModule(module);
    request
      .then(function (result) {
        snapshot.receipt = JSON.stringify(result, null, 2);
      })
      .catch(function (error) {
        snapshot.receipt = error.message;
      })
      .then(function () {
        snapshot.pending = "";
        render();
        return Promise.all([refreshStatus(), refreshLogs()]);
      });
  }

  function recordHandeyeResult(result) {
    var text = JSON.stringify(result, null, 2);
    snapshot.handeyeReceipt = text;
    snapshot.receipt = text;
  }

  function recordHandeyeLog(result) {
    var text = "===== " + (result.path || result.target || "handeye") + " =====\n" + (result.content || "");
    snapshot.handeyeReceipt = text;
    snapshot.receipt = text;
  }

  function invokeHandeye(action) {
    var requestFactory;
    var pendingLabel = "手眼标定";
    var confirmMessage = "";

    if (action === "start-cerebellum") {
      requestFactory = api.startHandeyeCerebellum;
      pendingLabel = "手眼标定-小脑";
      confirmMessage = "确认启动手眼标定-小脑？";
    } else if (action === "start-brain") {
      requestFactory = api.startHandeyeBrain;
      pendingLabel = "手眼标定-大脑流程";
      confirmMessage = "确认启动标定流程-大脑？";
    } else if (action === "stop") {
      requestFactory = api.stopHandeye;
      pendingLabel = "手眼标定停止";
      confirmMessage = "确认停止手眼标定？";
    } else if (action === "log-cerebellum") {
      requestFactory = function () { return api.getHandeyeLogs("cerebellum"); };
      pendingLabel = "小脑日志";
    } else if (action === "log-brain") {
      requestFactory = function () { return api.getHandeyeLogs("brain"); };
      pendingLabel = "标定日志";
    } else if (action === "log-report") {
      requestFactory = function () { return api.getHandeyeLogs("report"); };
      pendingLabel = "QC 报告";
    } else {
      return;
    }

    if (confirmMessage && !window.confirm(confirmMessage)) {
      return;
    }

    snapshot.pending = "handeye-" + action;
    snapshot.handeyeReceipt = "正在执行 " + pendingLabel + " ...";
    render();
    requestFactory()
      .then(function (result) {
        if (action.indexOf("log-") === 0) {
          recordHandeyeLog(result);
        } else {
          recordHandeyeResult(result);
        }
      })
      .catch(function (error) {
        var message = actionErrorText(error);
        snapshot.handeyeReceipt = message;
        snapshot.receipt = message;
      })
      .then(function () {
        snapshot.pending = "";
        render();
        return refreshStatus();
      });
  }

  function saveSettings(containerNameOverride) {
    var containerName = typeof containerNameOverride === "string" ? containerNameOverride.trim() : containerNameInput.value.trim();
    if (containerName) {
      containerNameInput.value = containerName;
    }
    var requestId = ++latestSettingsRequestId;
    latestStatusRequestId += 1;
    switchingContainerName = containerName || containerNameInput.value.trim();
    snapshot.pending = "settings";
    snapshot.receipt = switchingContainerName ? "正在切换到 " + switchingContainerName + " ..." : "正在保存配置...";
    render();
    api.updateSettings({
      container_name: containerName || containerNameInput.value.trim(),
      container_repo_root: containerRepoInput.value.trim(),
      container_python: containerPythonInput.value.trim()
    })
      .then(function (result) {
        if (requestId !== latestSettingsRequestId) {
          return;
        }
        snapshot.receipt = JSON.stringify(result, null, 2);
        applyContainerListPayload(result.containers_result || result.containers);
        if (result.status) {
          latestStatusRequestId += 1;
          applyStatusPayload(result.status, { skipLastResult: true });
        } else if (result.settings) {
          snapshot.status = snapshot.status || {};
          snapshot.status.settings = result.settings;
          snapshot.status.container_name = result.settings.container_name || snapshot.status.container_name;
          snapshot.status.container_running = Boolean(result.container_runtime && result.container_runtime.running);
          snapshot.status.container_runtime = result.container_runtime || snapshot.status.container_runtime;
        }
      })
      .catch(function (error) {
        if (requestId !== latestSettingsRequestId) {
          return;
        }
        snapshot.receipt = actionErrorText(error);
      })
      .then(function () {
        if (requestId !== latestSettingsRequestId) {
          return null;
        }
        snapshot.pending = "";
        switchingContainerName = "";
        render();
        if (!snapshot.status || !snapshot.status.settings) {
          return Promise.all([refreshStatus({ force: true }), refreshContainers()]);
        }
        return null;
      });
  }

  function applyContainerName(name) {
    var containerName = String(name || "").trim();
    if (!containerName) {
      snapshot.receipt = "请先选择一个容器";
      render();
      return;
    }
    containerQuickSelect.value = containerName;
    saveSettings(containerName);
  }

  function resetSettings() {
    if (!window.confirm("确认恢复默认容器？")) {
      return;
    }
    api.resetSettings()
      .then(function (result) {
        if (result && result.ok && result.settings) {
          containerNameInput.value = result.settings.container_name || "";
          containerRepoInput.value = result.settings.container_repo_root || "";
          saveSettings(result.settings.container_name);
        } else {
          snapshot.receipt = (result && result.message) || "恢复默认配置失败";
          render();
        }
      })
      .catch(function (error) {
        snapshot.receipt = actionErrorText(error);
        render();
      });
  }

  function showPage(page) {
    snapshot.currentPage = page;
    Object.keys(pages).forEach(function (key) {
      pages[key].classList.toggle("is-hidden", key !== page);
    });
    navTabs.forEach(function (tab) {
      tab.classList.toggle("is-active", tab.dataset.page === page);
    });
    if (page === "logs") {
      refreshLogs();
    }
    if (page === "tuning") {
      if (!snapshot.tuningActions.length) {
        refreshTuningActions();
      } else {
        refreshTuningValue();
      }
    }
    if (page === "advanced" && snapshot.advancedSection === "config" && !snapshot.configInfo) {
      refreshConfigInfo();
    }
  }

  function showDownload(name) {
    downloadLink.hidden = false;
    downloadLink.href = "/api/download/" + encodeURIComponent(name);
    downloadLink.textContent = "下载：" + name;
  }

  navTabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      showPage(tab.dataset.page);
    });
  });

  logTabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      snapshot.logTarget = tab.dataset.logTarget;
      logTabs.forEach(function (item) {
        item.classList.toggle("is-active", item === tab);
      });
      refreshLogs();
    });
  });

  actionButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      invokeAction(button.dataset.action);
    });
  });

  moduleButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      invokeModule(button.dataset.module, button.dataset.moduleAction);
    });
  });

  handeyeButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      invokeHandeye(button.dataset.handeyeAction);
    });
  });

  refreshButton.addEventListener("click", refreshStatus);
  if (advancedSectionSelect) {
    advancedSectionSelect.addEventListener("change", function () {
      snapshot.advancedSection = advancedSectionSelect.value;
      saveAdvancedSection(snapshot.advancedSection);
      render();
      if (snapshot.advancedSection === "config" && !snapshot.configInfo) {
        refreshConfigInfo();
      }
    });
  }
  if (configSectionSelect) {
    configSectionSelect.addEventListener("change", function () {
      snapshot.advancedSection = "config";
      snapshot.configSection = configSectionSelect.value;
      saveAdvancedSection(snapshot.advancedSection);
      saveConfigSectionChoice(snapshot.configSection);
      render();
    });
  }
  containerQuickSelect.addEventListener("change", function () {
    if (containerQuickSelect.value) {
      containerNameInput.value = containerQuickSelect.value;
      applyContainerName(containerQuickSelect.value);
    }
  });
  applySelectedContainerButton.addEventListener("click", function () {
    applyContainerName(containerQuickSelect.value);
  });
  refreshContainersButton.addEventListener("click", refreshContainers);
  tuningModuleSelect.addEventListener("change", function () {
    if (!confirmDiscardTuningChanges()) {
      tuningModuleSelect.value = snapshot.tuningModule;
      return;
    }
    clearTuningEditState();
    snapshot.tuningModule = tuningModuleSelect.value;
    var module = selectedTuningModule();
    var groups = (module && module.groups) || [];
    snapshot.tuningGroup = groups.length ? groups[0].id : "";
    snapshot.tuningAction = "";
    snapshot.tuningPayload = null;
    render();
    if (snapshot.tuningAction) {
      refreshTuningValue({ skipDiscardConfirm: true });
    }
  });
  tuningGroupSelect.addEventListener("change", function () {
    if (!confirmDiscardTuningChanges()) {
      tuningGroupSelect.value = snapshot.tuningGroup;
      return;
    }
    clearTuningEditState();
    snapshot.tuningGroup = tuningGroupSelect.value;
    snapshot.tuningAction = "";
    snapshot.tuningPayload = null;
    render();
    if (snapshot.tuningAction) {
      refreshTuningValue({ skipDiscardConfirm: true });
    }
  });
  tuningActionSelect.addEventListener("change", function () {
    if (!confirmDiscardTuningChanges()) {
      tuningActionSelect.value = snapshot.tuningAction;
      return;
    }
    clearTuningEditState();
    snapshot.tuningAction = tuningActionSelect.value;
    snapshot.tuningPayload = null;
    refreshTuningValue({ skipDiscardConfirm: true });
  });
  tuningReadButton.addEventListener("click", refreshTuningValue);
  tuningOffsetButton.addEventListener("click", applyTuningOffset);
  tuningApplyButton.addEventListener("click", applyTuning);
  refreshLogsButton.addEventListener("click", refreshLogs);
  refreshConfigButton.addEventListener("click", refreshConfigInfo);
  saveRosDomainButton.addEventListener("click", saveRosDomainConfig);
  saveBehaviorTreeButton.addEventListener("click", saveBehaviorTreeConfig);
  configRobotSnInput.addEventListener("input", updateRobotTopicPreview);
  saveRobotConfigButton.addEventListener("click", saveRobotConfig);
  detectCameraButton.addEventListener("click", detectCameras);
  saveCameraConfigButton.addEventListener("click", saveCameraConfig);
  saveCoffeeDrinksButton.addEventListener("click", saveCoffeeDrinks);
  saveCoffeeMachineButton.addEventListener("click", saveCoffeeMachineConfig);
  saveSettingsButton.addEventListener("click", saveSettings);
  resetSettingsButton.addEventListener("click", resetSettings);
  clearLogsButton.addEventListener("click", function () {
    if (!window.confirm("确认清空当前日志视图？")) {
      return;
    }
    api.clearLogs(snapshot.logTarget).then(refreshLogs).catch(function (error) {
      logView.textContent = error.message;
    });
  });
  exportLogsButton.addEventListener("click", function () {
    api.exportLogs(snapshot.logTarget)
      .then(function (result) {
        snapshot.receipt = JSON.stringify(result, null, 2);
        if (result.archive_name) {
          showDownload(result.archive_name);
        }
        render();
      })
      .catch(function (error) {
        snapshot.receipt = error.message;
        render();
      });
  });
  exportFullLogsButton.addEventListener("click", function () {
    api.exportFullLogs()
      .then(function (result) {
        snapshot.receipt = JSON.stringify(result, null, 2);
        if (result.archive_name) {
          showDownload(result.archive_name);
        }
        render();
      })
      .catch(function (error) {
        snapshot.receipt = error.message;
        render();
      });
  });
  exportContainerLogsButton.addEventListener("click", function () {
    api.exportContainerLogs()
      .then(function (result) {
        snapshot.receipt = JSON.stringify(result, null, 2);
        if (result.archive_name) {
          showDownload(result.archive_name);
        }
        render();
      })
      .catch(function (error) {
        snapshot.receipt = error.message;
        render();
      });
  });

  if (receiptToggle) {
    receiptToggle.addEventListener("change", function () {
      snapshot.showReceipts = receiptToggle.checked;
      saveReceiptVisibility(snapshot.showReceipts);
      render();
    });
  }

  [containerNameInput, containerRepoInput, containerPythonInput].forEach(function (input) {
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        saveSettings();
      }
    });
  });

  configRobotSnInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      saveRobotConfig();
    }
  });
  rosDomainInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      saveRosDomainConfig();
    }
  });
  behaviorTreeSelect.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      saveBehaviorTreeConfig();
    }
  });
  configCameraSnInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      saveCameraConfig();
    }
  });
  [coffeeMachineSnInput, coffeeMachineBaseUrlInput].forEach(function (input) {
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        saveCoffeeMachineConfig();
      }
    });
  });

  tuningOffsetInputs.forEach(function (input) {
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        applyTuningOffset();
      }
    });
  });

  render();
  Promise.all([refreshStatus(), refreshContainers(), refreshTuningActions()]).then(refreshLogs);
  window.setInterval(refreshStatus, 3000);
  window.setInterval(function () {
    if (snapshot.currentPage === "logs") {
      refreshLogs();
    }
  }, 5000);
})();
