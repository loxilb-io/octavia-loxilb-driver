"""Unit tests for the LoxiLB API client."""

import json
from unittest import mock

from oslo_config import cfg

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.common import constants
from octavia_loxilb_driver.tests.unit import base

CONF = cfg.CONF


class TestLoxiLBAPIClient(base.TestCase):
    """Test cases         # Mock connection error
        self.session_mock.request.side_effect = requests.exceptions.ConnectionError(
            "Connection refused"
        )

        # Call method and verify exception (wrapped in RetryError)
        with self.assertRaises(RetryError):
            self.client.get("/some/path")

        # Mock timeout error
        self.session_mock.request.side_effect = requests.exceptions.Timeout(
            "Request timed out"
        )

        # Call method and verify exception (wrapped in RetryError)
        with self.assertRaises(RetryError):
            self.client.get("/some/path")nt."""

    def setUp(self):
        super().setUp()

        # Mock requests.Session
        self.session_mock = mock.MagicMock()
        self.session_patch = mock.patch(
            "requests.Session", return_value=self.session_mock
        )
        self.session_patch.start()

        # Create client
        self.client = LoxiLBAPIClient()

        # Reset the session mock after construction: the client now performs a
        # connect-time GET /version for per-version adapter discovery (MATRIX-01).
        # Per-test `assert_called_once_with` assertions concern the operation
        # under test, not the one-shot construction-time discovery call.
        self.session_mock.request.reset_mock(return_value=True, side_effect=True)

        # Set up common test data
        self.test_lb_data = {
            "serviceArguments": {
                "externalIP": "192.168.1.100",
                "port": 80,
                "protocol": "tcp",
                "name": "test-lb",
            },
            "endpoints": [{"endpointIP": "10.0.0.1", "weight": 1, "targetPort": 8080}],
        }

    def test_create_loadbalancer(self):
        """Test create_loadbalancer method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"id": "123"}
        mock_response.content = json.dumps({"id": "123"}).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.create_loadbalancer(self.test_lb_data)

        # Verify
        self.session_mock.request.assert_called_once_with(
            "POST",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['loadbalancer']}",
            json=self.test_lb_data,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual({"id": "123"}, result)

    def test_list_loadbalancers(self):
        """Test list_loadbalancers method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"lbAttr": [self.test_lb_data]}
        mock_response.content = json.dumps({"lbAttr": [self.test_lb_data]}).encode(
            "utf-8"
        )
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.list_loadbalancers()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['loadbalancer_all']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual([self.test_lb_data], result)

    def test_get_endpoints_parses_attr(self):
        """#42: get_endpoints parses the JSON body and returns the 'Attr' list.

        Regression: get_endpoints used _make_request directly (returns the raw
        requests.Response) then called response.get('Attr'), which raised
        "'Response' object has no attribute 'get'". This was latent until #42
        made it the live per-member health read path. It must mirror
        list_loadbalancers (parse .json()).
        """
        eps = [
            {"hostName": "10.2.1.91", "currState": "nok", "probePort": 81},
            {"hostName": "10.2.2.242", "currState": "ok", "probePort": 81},
        ]
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"Attr": eps}
        mock_response.content = json.dumps({"Attr": eps}).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        result = self.client.get_endpoints()

        self.assertEqual(result, eps)
        self.assertEqual(result[0]["currState"], "nok")

    def test_get_cistate_parses_attr(self):
        """HA-02: get_cistate parses the {Attr:[...]} envelope into a list.

        Mirrors get_endpoints (parse .json(), return the 'Attr' list). The
        cistate response is the CIStatusGetEntry list per
        3rdparty/loxilb/api/swagger.yml -> definitions key CIStatusGetEntry.
        """
        attr = [
            {"instance": "default", "state": "MASTER",
             "vip": "10.0.0.4/32", "sync": 0}
        ]
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"Attr": attr}
        mock_response.content = json.dumps({"Attr": attr}).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        result = self.client.get_cistate()

        self.assertEqual(result, attr)
        self.assertEqual(result[0]["state"], "MASTER")

    def test_get_cistate_gets_cistate_all_path(self):
        """get_cistate GETs constants.API_PATHS['cistate_all']."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"Attr": []}
        mock_response.content = json.dumps({"Attr": []}).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        self.client.get_cistate()

        called_path = self.session_mock.request.call_args[0][1]
        self.assertIn(constants.API_PATHS["cistate_all"], called_path)
        self.assertEqual(
            constants.API_PATHS["cistate_all"], "/netlox/v1/config/cistate/all"
        )

    def test_get_cistate_empty_on_missing_attr(self):
        """Response of {} or without 'Attr' -> get_cistate returns []."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mock_response.content = json.dumps({}).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        self.assertEqual(self.client.get_cistate(), [])

    def test_post_bfd_session_builds_body_and_posts(self):
        """HA-AS-02/U1: post_bfd_session POSTs a BfdEntry to /config/bfd.

        Body must carry instance (default llb-inst0), remoteIp/sourceIp, and the
        injected interval/retryCount.
        """
        mock_response = mock.MagicMock()
        mock_response.status_code = 204
        mock_response.json.return_value = {"Result": "Success"}
        mock_response.content = json.dumps({"Result": "Success"}).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        self.client.post_bfd_session(
            remote_ip="10.0.0.6",
            source_ip="10.0.0.5",
            interval=100000,
            retry_count=3,
        )

        method, url = (
            self.session_mock.request.call_args[0][0],
            self.session_mock.request.call_args[0][1],
        )
        body = self.session_mock.request.call_args[1]["json"]
        self.assertEqual(method, "POST")
        self.assertIn(constants.API_PATHS["bfd"], url)
        self.assertEqual(constants.API_PATHS["bfd"], "/netlox/v1/config/bfd")
        self.assertEqual(body["instance"], constants.LOXILB_CI_DEFAULT_INSTANCE)
        self.assertEqual(body["remoteIp"], "10.0.0.6")
        self.assertEqual(body["sourceIp"], "10.0.0.5")
        self.assertEqual(body["interval"], 100000)
        self.assertEqual(body["retryCount"], 3)

    def test_post_bfd_session_clamps_sub_floor_interval(self):
        """loxilb rejects interval < 100000us; the client clamps up so a low
        operator value can never 400 the POST."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 204
        mock_response.content = b""
        self.session_mock.request.return_value = mock_response

        self.client.post_bfd_session(
            remote_ip="10.0.0.6", source_ip="10.0.0.5", interval=50000
        )

        body = self.session_mock.request.call_args[1]["json"]
        self.assertEqual(
            body["interval"], constants.LOXILB_BFD_MIN_TX_INTERVAL_US
        )

    def test_delete_bfd_session_targets_remote_ip_path(self):
        """delete_bfd_session DELETEs /config/bfd/remoteIP/{ip} with instance."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 204
        mock_response.content = b""
        self.session_mock.request.return_value = mock_response

        result = self.client.delete_bfd_session(remote_ip="10.0.0.6")

        method, url = (
            self.session_mock.request.call_args[0][0],
            self.session_mock.request.call_args[0][1],
        )
        params = self.session_mock.request.call_args[1]["params"]
        self.assertEqual(method, "DELETE")
        self.assertIn(
            f"{constants.API_PATHS['bfd_remote']}/10.0.0.6", url
        )
        self.assertEqual(params["instance"], constants.LOXILB_CI_DEFAULT_INSTANCE)
        self.assertTrue(result)

    def test_get_loadbalancer_by_service(self):
        """Test get_loadbalancer_by_service method."""
        # Mock response for list_loadbalancers
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"lbAttr": [self.test_lb_data]}
        mock_response.content = json.dumps({"lbAttr": [self.test_lb_data]}).encode(
            "utf-8"
        )
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_loadbalancer_by_service("192.168.1.100", 80, "tcp")

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['loadbalancer_all']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual(self.test_lb_data, result)

    def test_get_loadbalancer_by_name(self):
        """Test get_loadbalancer_by_name method."""
        # Mock response for list_loadbalancers
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"lbAttr": [self.test_lb_data]}
        mock_response.content = json.dumps({"lbAttr": [self.test_lb_data]}).encode(
            "utf-8"
        )
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_loadbalancer_by_name("test-lb")

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['loadbalancer_all']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual(self.test_lb_data, result)

    def test_delete_loadbalancer_rule(self):
        """Test delete_loadbalancer_rule method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 204
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.delete_loadbalancer_rule("192.168.1.100", 80, "tcp")

        # Verify
        expected_path = (
            f"{constants.API_PATHS['loadbalancer_by_service']}/192.168.1.100"
            f"/port/80/protocol/tcp"
        )
        self.session_mock.request.assert_called_once_with(
            "DELETE",
            f"{self.client.endpoints[0]['url']}{expected_path}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertTrue(result)

    def test_delete_loadbalancer_by_name(self):
        """Test delete_loadbalancer_by_name method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 204
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.delete_loadbalancer_by_name("test-lb")

        # Verify
        expected_path = f"{constants.API_PATHS['loadbalancer_by_name']}/test-lb"
        self.session_mock.request.assert_called_once_with(
            "DELETE",
            f"{self.client.endpoints[0]['url']}{expected_path}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertTrue(result)

    def test_delete_all_loadbalancers(self):
        """Test delete_all_loadbalancers method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 204
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.delete_all_loadbalancers()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "DELETE",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['loadbalancer_all']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertTrue(result)

    def test_get_status(self):
        """Test get_status method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"status": "ok"}
        mock_response.content = json.dumps({"status": "ok"}).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_status()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['status']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual({"status": "ok"}, result)

    def test_health_check(self):
        """Test health_check method."""
        # Mock get_status
        with mock.patch.object(self.client, "get_status") as mock_get_status:
            mock_get_status.return_value = {"status": "ok"}

            # Call method
            result = self.client.health_check()

            # Verify
            mock_get_status.assert_called_once()
            self.assertTrue(result)

    def test_health_check_failure(self):
        """Test health_check method with failure."""
        # Mock get_status
        with mock.patch.object(self.client, "get_status") as mock_get_status:
            mock_get_status.return_value = {}

            # Call method
            result = self.client.health_check()

            # Verify
            mock_get_status.assert_called_once()
            self.assertFalse(result)

    def test_get_metrics(self):
        """Test get_metrics method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_metrics = "# HELP loxilb_processed_bytes Total bytes processed\n# TYPE loxilb_processed_bytes counter\nloxilb_processed_bytes 1024"
        mock_response.json.return_value = mock_metrics
        mock_response.content = mock_metrics.encode("utf-8")
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_metrics()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['metrics']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual(mock_metrics, result)

    def test_get_lb_rule_count_metrics(self):
        """Test get_lb_rule_count_metrics method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_metrics = {"lbRuleCount": 5}
        mock_response.json.return_value = mock_metrics
        mock_response.content = json.dumps(mock_metrics).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_lb_rule_count_metrics()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['metrics_lbrulecount']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual(mock_metrics, result)

    def test_get_lb_processed_traffic_metrics(self):
        """Test get_lb_processed_traffic_metrics method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_metrics = {"bytesProcessed": 1024, "packetsProcessed": 10}
        mock_response.json.return_value = mock_metrics
        mock_response.content = json.dumps(mock_metrics).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_lb_processed_traffic_metrics()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['metrics_lbprocessedtraffic']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual(mock_metrics, result)

    def test_get_endpoint_distribution_traffic_metrics(self):
        """Test get_endpoint_distribution_traffic_metrics method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_metrics = {
            "test-lb": {"10.0.0.1": {"bytesProcessed": 512, "packetsProcessed": 5}}
        }
        mock_response.json.return_value = mock_metrics
        mock_response.content = json.dumps(mock_metrics).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_endpoint_distribution_traffic_metrics()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['metrics_epdisttraffic']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual(mock_metrics, result)

    def test_get_service_distribution_traffic_metrics(self):
        """Test get_service_distribution_traffic_metrics method."""
        # Mock response
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_metrics = {"test-lb": {"bytesProcessed": 1024, "packetsProcessed": 10}}
        mock_response.json.return_value = mock_metrics
        mock_response.content = json.dumps(mock_metrics).encode("utf-8")
        self.session_mock.request.return_value = mock_response

        # Call method
        result = self.client.get_service_distribution_traffic_metrics()

        # Verify
        self.session_mock.request.assert_called_once_with(
            "GET",
            f"{self.client.endpoints[0]['url']}{constants.API_PATHS['metrics_servicedisttraffic']}",
            json=None,
            params={},
            timeout=CONF.loxilb.api_timeout,
        )
        self.assertEqual(mock_metrics, result)


    # def test_error_handling(self):
    #     """Test error handling in API client."""
    #     from tenacity import RetryError
        
    #     # Mock response for 404
    #     mock_response = mock.MagicMock()
    #     mock_response.status_code = 404
    #     mock_response.text = "Not found"
    #     self.session_mock.request.return_value = mock_response

    #     # Call method and verify exception (wrapped in RetryError)
    #     with self.assertRaises(RetryError):
    #         self.client.get("/some/path")

    #     # Mock response for 409
    #     mock_response.status_code = 409
    #     mock_response.text = "Conflict"

    #     # Call method and verify exception (wrapped in RetryError)
    #     with self.assertRaises(RetryError):
    #         self.client.get("/some/path")

    #     # Mock response for 401
    #     mock_response.status_code = 401
    #     mock_response.text = "Unauthorized"

    #     # Call method and verify exception (wrapped in RetryError)
    #     with self.assertRaises(RetryError):
    #         self.client.get("/some/path")

    #     # Mock response for 500
    #     mock_response.status_code = 500
    #     mock_response.text = "Server error"

    #     # Call method and verify exception (wrapped in RetryError)
    #     with self.assertRaises(RetryError):
    #         self.client.get("/some/path")

    #     # Mock connection error
    #     self.session_mock.request.side_effect = requests.exceptions.ConnectionError(
    #         "Connection refused"
    #     )

    #     # Call method and verify exception (wrapped in RetryError)
    #     with self.assertRaises(RetryError):
    #         self.client.get("/some/path")

    #     # Mock timeout error
    #     self.session_mock.request.side_effect = requests.exceptions.Timeout(
    #         "Request timed out"
    #     )

    #     # Call method and verify exception
    #     with self.assertRaises(exceptions.LoxiLBTimeoutException):
    #         self.client.get_status()
