(function () {
  var tokenKey = "alphabrain_power_web_token";
  var url = new URL(window.location.href);
  var tokenFromUrl = url.searchParams.get("token");
  if (tokenFromUrl) {
    window.localStorage.setItem(tokenKey, tokenFromUrl);
  }

  function token() {
    return window.localStorage.getItem(tokenKey) || "";
  }

  function requestJson(path, options) {
    var requestOptions = options || {};
    var headers = requestOptions.headers || {};
    headers.Accept = "application/json";
    if (requestOptions.body && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    if (token()) {
      headers.Authorization = "Bearer " + token();
      headers["X-AlphaBrain-Token"] = token();
    }
    requestOptions.headers = headers;

    return fetch(path, requestOptions)
      .then(function (response) {
        return response
          .json()
          .catch(function () {
            return {};
          })
          .then(function (payload) {
            if (!response.ok) {
              var errorPayload = payload.detail || payload;
              var error = new Error(JSON.stringify(errorPayload, null, 2));
              error.payload = errorPayload;
              error.status = response.status;
              throw error;
            }
            return payload;
          });
      });
  }

  function post(path, payload) {
    return requestJson(path, {
      method: "POST",
      body: JSON.stringify(payload || {})
    });
  }

  window.PowerWebApi = {
    getStatus: function () {
      return requestJson("/api/status");
    },
    getSettings: function () {
      return requestJson("/api/settings");
    },
    getContainers: function () {
      return requestJson("/api/containers");
    },
    updateSettings: function (payload) {
      return post("/api/settings", payload);
    },
    resetSettings: function () {
      return post("/api/settings/reset");
    },
    getTuningActions: function () {
      return requestJson("/api/tuning/actions");
    },
    getTuningModules: function () {
      return requestJson("/api/tuning/modules");
    },
    getTuningGroupActions: function (moduleId, groupId) {
      return requestJson(
        "/api/tuning/modules/" + encodeURIComponent(moduleId) +
          "/groups/" + encodeURIComponent(groupId) + "/actions"
      );
    },
    getTuningAction: function (action) {
      return requestJson("/api/tuning/actions/" + encodeURIComponent(action));
    },
    getTuningGroupAction: function (moduleId, groupId, action) {
      return requestJson(
        "/api/tuning/modules/" + encodeURIComponent(moduleId) +
          "/groups/" + encodeURIComponent(groupId) +
          "/actions/" + encodeURIComponent(action)
      );
    },
    updateTuningAction: function (action, payload) {
      return post("/api/tuning/actions/" + encodeURIComponent(action), payload);
    },
    readCurrentArmPose: function (action) {
      return post("/api/tuning/actions/" + encodeURIComponent(action) + "/current-arm-pose");
    },
    updateTuningGroupAction: function (moduleId, groupId, action, payload) {
      return post(
        "/api/tuning/modules/" + encodeURIComponent(moduleId) +
          "/groups/" + encodeURIComponent(groupId) +
          "/actions/" + encodeURIComponent(action),
        payload
      );
    },
    getConfigInfo: function () {
      return requestJson("/api/config-info");
    },
    updateConfigInfo: function (section, payload) {
      return post("/api/config-info/" + encodeURIComponent(section), payload);
    },
    detectConfigCameras: function () {
      return post("/api/config-info/detect-cameras");
    },
    getLogs: function (target) {
      return requestJson("/api/logs?target=" + encodeURIComponent(target || "all") + "&line_count=500");
    },
    clearLogs: function (target) {
      return post("/api/logs/clear", { target: target || "all" });
    },
    exportLogs: function (target) {
      return post("/api/logs/export", { target: target || "all" });
    },
    exportFullLogs: function () {
      return post("/api/logs/export-full");
    },
    exportContainerLogs: function () {
      return post("/api/logs/export-container");
    },
    startHandeyeCerebellum: function () {
      return post("/api/handeye/cerebellum/start");
    },
    startHandeyeBrain: function () {
      return post("/api/handeye/brain/start");
    },
    stopHandeye: function () {
      return post("/api/handeye/stop");
    },
    getHandeyeLogs: function (target) {
      return requestJson("/api/handeye/logs?target=" + encodeURIComponent(target || "brain") + "&line_count=800");
    },
    postAction: function (action, payload) {
      return post("/api/" + action, payload);
    },
    startModule: function (module) {
      return post("/api/modules/" + encodeURIComponent(module) + "/start");
    },
    stopModule: function (module) {
      return post("/api/modules/" + encodeURIComponent(module) + "/stop");
    }
  };
})();
