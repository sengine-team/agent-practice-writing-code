#!/usr/bin/env bats
@test "static checks never execute this test" {
	touch BODY_EXECUTED
}
