# ShellSpec DSL; the resolver's --shell adapter selects this shell and script children.
Describe 'portable child behavior'
  It 'preserves one argument containing spaces'
    When run script ./hello.sh 'two words'
    The status should be success
    The output should eq 'hello <two words>'
  End
  It 'observes the selected child executable (Linux-only instrumentation)'
    When run script ./observe.sh
    The status should be success
    The output should match pattern '*sh*'
  End
End
